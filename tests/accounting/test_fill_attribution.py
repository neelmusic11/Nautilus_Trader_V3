from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.accounting.test_012_accounting_journal import (
    _append,
    _posting,
    _pool_epoch,
    _venue_event,
    accounting_journal_pg,  # noqa: F401
)


ROOT = Path(__file__).resolve().parents[2]


def _load(name: str):
    path = ROOT / "ops/accounting-coordinator" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


ledger = _load("ledger")
attribution = _load("attribution")
repository = _load("repository")


def _original(kind: str, amount: str, *, asset: str = "USDT"):
    return ledger.JournalEvent(
        idempotency_key="venue:income-7",
        event_type=kind,
        currency="USDT",
        asset=asset,
        amount=Decimal(amount),
        event_time_ms=1_700_000_000_000,
        source_identity="binance-income-7",
        source_payload_hash="source-hash",
        postings=(ledger.Posting(
            "HOUSE", "HOUSE/UNATTRIBUTED", kind, Decimal(amount), "USDT", asset,
        ),),
    )


def _fill(**changes):
    values = dict(
        strategy_id="S3",
        client_order_id="client-3",
        venue_order_id="venue-order-3",
        venue_trade_id="991",
        instrument_id="BTCUSDT-PERP.BINANCE",
        position_side="LONG",
        commission_amount=None,
        commission_asset=None,
        commission_currency=None,
        fee_price=None,
        fee_price_source=None,
        fee_price_at_ms=None,
    )
    values.update(changes)
    return attribution.FillEvidence(**values)


def test_exact_trade_identity_reclassifies_realized_once_without_pool_economics():
    original = _original("TRADE_REALIZED_PNL", "-1.234567890123456789")
    event = attribution.attribute_fill(
        original,
        venue_trade_id="991",
        evidence=_fill(),
    )

    assert event.amount == Decimal("0")
    assert event.reclassifies_identity == original.idempotency_key
    assert event.source_identity is None
    assert event.compensates_identity is None
    assert event.postings == (
        ledger.Posting("HOUSE", "HOUSE/UNATTRIBUTED", "TRADE_REALIZED_PNL", Decimal("1.234567890123456789"), "USDT", "USDT"),
        ledger.Posting("STRATEGY", "S3", "TRADE_REALIZED_PNL", Decimal("-1.234"), "USDT", "USDT"),
        ledger.Posting("HOUSE", "HOUSE/ROUNDING", "ROUNDING", Decimal("-0.000567890123456789"), "USDT", "USDT"),
    )
    combined = ledger.rebuild_projection((original, event))
    assert combined.balance("HOUSE", "HOUSE/UNATTRIBUTED", "TRADE_REALIZED_PNL", "USDT", "USDT") == 0
    assert sum((posting.amount for posting in original.postings + event.postings), Decimal("0")) == original.amount


def test_fill_trade_identity_mismatch_stays_unattributed():
    with pytest.raises(attribution.AttributionUnavailable, match="trade identity"):
        attribution.attribute_fill(
            _original("TRADE_REALIZED_PNL", "2"),
            venue_trade_id="different",
            evidence=_fill(),
        )


def test_direct_usdt_fee_belongs_to_fill_owner_with_original_exchange_sign():
    original = _original("COMMISSION", "-0.123456789012345678")
    event = attribution.attribute_fill(
        original,
        venue_trade_id="991",
        evidence=_fill(
            commission_amount=Decimal("0.123456789012345678"),
            commission_asset="USDT",
            commission_currency="USDT",
        ),
    )
    assert event.postings[1].amount == Decimal("-0.123")
    assert event.postings[2].amount == Decimal("-0.000456789012345678")

    with pytest.raises(attribution.AttributionUnavailable, match="currency"):
        attribution.attribute_fill(
            original,
            venue_trade_id="991",
            evidence=_fill(
                commission_amount=Decimal("0.123456789012345678"),
                commission_asset="USDT",
                commission_currency="EUR",
            ),
        )


def test_non_usdt_fee_requires_contemporaneous_exact_valuation():
    original = _original("COMMISSION", "-0.6")
    missing = _fill(
        commission_amount=Decimal("0.002"), commission_asset="BNB",
        commission_currency="USDT",
    )
    with pytest.raises(attribution.AttributionUnavailable, match="valuation"):
        attribution.attribute_fill(original, venue_trade_id="991", evidence=missing)

    stale = _fill(
        commission_amount=Decimal("0.002"), commission_asset="BNB",
        commission_currency="USDT",
        fee_price=Decimal("300"), fee_price_source="binance_mark",
        fee_price_at_ms=original.event_time_ms + 1,
    )
    with pytest.raises(attribution.AttributionUnavailable, match="contemporaneous"):
        attribution.attribute_fill(original, venue_trade_id="991", evidence=stale)

    exact = attribution.attribute_fill(
        original,
        venue_trade_id="991",
        evidence=_fill(
            commission_amount=Decimal("0.002"), commission_asset="BNB",
            commission_currency="USDT",
            fee_price=Decimal("300"), fee_price_source="binance_mark",
            fee_price_at_ms=original.event_time_ms,
        ),
    )
    assert exact.postings[1].amount == Decimal("-0.600")
    assert len(exact.postings) == 2
    assert all(posting.account_key != "HOUSE/ROUNDING" for posting in exact.postings)


def test_pg_writer_protected_fill_evidence_is_decimal_fail_open():
    from nui.sdk.pg_trade_writer import record_order_fill_evidence

    class Cursor:
        def __init__(self, conn): self.conn = conn
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def execute(self, sql, params): self.conn.call = (" ".join(sql.split()), params)
        def fetchone(self): return (77,)

    class Connection:
        closed = False

        def __init__(self):
            self.call = None
            self.commits = 0
            self.rollbacks = 0

        def cursor(self): return Cursor(self)
        def commit(self): self.commits += 1
        def rollback(self): self.rollbacks += 1

    connection = Connection()
    assert record_order_fill_evidence(
        connection,
        order_event_id=77,
        pool_key="binance_usdtm_futures",
        # The bridge must pass the existing FILLED row's native actor identity.
        strategy_id="S3-NT-001",
        client_order_id="client-3",
        instrument_id="BTCUSDT-PERP.BINANCE",
        venue_order_id="venue-order-3",
        venue_trade_id="991",
        venue_fill_id="fill-991",
        venue_event_id="event-991",
        position_id="position-3",
        venue_position_id="BTCUSDT-PERP.BINANCE-LONG",
        position_side="LONG",
        commission_amount=Decimal("0.000100000000000001"),
        commission_asset="USDT",
        commission_currency="USDT",
        fee_price=None,
        fee_price_source=None,
        fee_price_at=None,
    ) is True
    sql, params = connection.call
    assert "public.record_strategy_fill_evidence" in sql
    assert params[12] == Decimal("0.000100000000000001")
    assert connection.commits == 1

    assert record_order_fill_evidence(
        connection,
        order_event_id=77, pool_key="pool", strategy_id="S3",
        client_order_id="client", instrument_id="BTC", venue_order_id="order",
        venue_trade_id="trade", venue_fill_id=None, venue_event_id=None,
        position_id=None, venue_position_id=None, position_side="LONG",
        commission_amount=0.1, commission_asset="USDT", commission_currency="USDT",
    ) is False


def test_coordinator_appends_only_exact_trade_to_intent_correlated_attribution():
    # Keep the dynamically loaded coordinator modules on one shared ledger
    # identity even when the wider accounting suite collects other loaders.
    active_ledger = _load("ledger")
    _load("attribution")
    _load("repository")
    _load("reconciliation")
    main = _load("main")
    source = SimpleNamespace(
        income_type="REALIZED_PNL", asset="USDT", amount=Decimal("2.3456"),
        symbol="BTCUSDT",
        venue_identity="income-991", raw_payload_hash="hash",
        event_time_ms=1_700_000_000_000, venue_trade_id="991",
        source_event_id=17,
    )
    original = active_ledger.futures_income_journal_event(source)

    class Repo:
        def __init__(self):
            self.appended = []
            self.lookups = []

        def load_journal_events(self, epoch_id): return (original, *self.appended)
        def load_exact_fill_evidence(
            self, *, epoch_id, instrument_id, venue_trade_id,
            venue_order_id=None,
        ):
            self.lookups.append((
                epoch_id, instrument_id, venue_trade_id, venue_order_id,
            ))
            return {
                "strategy_id": "S3", "client_order_id": "client-3",
                "venue_order_id": "order-3", "venue_trade_id": "991",
                "instrument_id": "BTCUSDT-PERP.BINANCE", "position_side": "LONG",
                "commission_amount": None, "commission_asset": None,
                "commission_currency": None,
                "fee_price": None, "fee_price_source": None, "fee_price_at_ms": None,
            }
        def append_journal_event(self, *, epoch_id, source_event_id, event):
            assert source_event_id is None
            self.appended.append(event)

    repo = Repo()
    projection = active_ledger.rebuild_projection((original,))
    main._append_exact_fill_attributions(
        repository=repo, epoch_id="epoch-3", durable_sources=(source,),
        incremental=projection,
    )
    assert repo.lookups == [(
        "epoch-3", "BTCUSDT-PERP.BINANCE", "991", None,
    )]
    assert len(repo.appended) == 1
    assert repo.appended[0].postings[1].account_key == "S3"

    # Replay is linked/idempotent and does not append a second attribution.
    main._append_exact_fill_attributions(
        repository=repo, epoch_id="epoch-3", durable_sources=(source,),
        incremental=projection,
    )
    assert len(repo.appended) == 1


def test_repository_manager_owner_comes_from_exact_entry_intent_not_fill_actor():
    repository = _load("repository")

    class Cursor:
        def __init__(self, connection): self.connection = connection
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def execute(self, sql, params):
            self.connection.sql = " ".join(sql.split())
            self.connection.params = params
        def fetchall(self):
            return [(
                "S3", "client-3", "order-3", "991",
                    "BTCUSDT-PERP.BINANCE", "LONG", Decimal("0.1"),
                    "USDT", "USDT", None, None, None, 41, "pool-3",
                )]

    class Connection:
        def cursor(self): return Cursor(self)

    connection = Connection()
    repo = repository.AccountingRepository(connection, revision="task-3.3")
    evidence = repo.load_exact_fill_evidence(
        epoch_id="epoch-3", instrument_id="BTCUSDT-PERP.BINANCE",
        venue_trade_id="991", venue_order_id="order-3",
    )
    assert evidence["strategy_id"] == "S3"
    assert evidence["commission_currency"] == "USDT"
    assert "SELECT intent.strategy_id" in connection.sql
    assert "intent.client_order_id = fill.client_order_id" in connection.sql
    assert "intent.position_side = fill.position_side" in connection.sql
    assert "fill.strategy_id" not in connection.sql
    assert connection.params == (
        "epoch-3", "991", "BTCUSDT-PERP.BINANCE", "order-3", "order-3",
    )


def test_live_exit_fill_resolves_owner_through_exact_open_position_identity(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    repository = _load("repository")
    pool_key = "exit-position-attribution"
    fill_call = (
        "SELECT public.record_strategy_fill_evidence("
        "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
    )
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "side,order_type,quantity,price,ts_event,ts_init,request_id,pool_id,"
            "epoch_id,position_side,desired_capital,desired_quantity,"
            "desired_notional,intent_config_hash) VALUES "
            "('ENTRY_INTENT','TRADER','S3','BTCUSDT-PERP.BINANCE','open-client',"
            "'BUY','MARKET',0.01,60000,1700000000000000000,"
            "1700000000000000001,'open-request',%s,%s,'LONG',600,0.01,600,"
            "'config-hash')",
            (pool_id, epoch_id),
        )
        native_fill_ids = []
        for client_order_id, venue_order_id in (
            ("open-client", "open-venue"),
            ("exit-client", "exit-venue"),
        ):
            cursor.execute(
                "INSERT INTO order_events "
                "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_order_id,ts_event,ts_init) VALUES "
                "('FILLED','TRADER','S3-NT-001','BTCUSDT-PERP.BINANCE',%s,%s,"
                "1700000000000000000,1700000000000000001) RETURNING id",
                (client_order_id, venue_order_id),
            )
            native_fill_ids.append(cursor.fetchone()[0])
        cursor.execute("SET ROLE strategy_user")
        for order_event_id, client_order_id, venue_order_id, trade_id in (
            (native_fill_ids[0], "open-client", "open-venue", "991-open"),
            (native_fill_ids[1], "exit-client", "exit-venue", "992-exit"),
        ):
            cursor.execute(
                fill_call,
                (
                    order_event_id, pool_key, "S3-NT-001", client_order_id,
                    "BTCUSDT-PERP.BINANCE", venue_order_id, trade_id, None, None,
                    "native-position-3", "BTCUSDT-PERP.BINANCE-LONG", "LONG",
                    None, None, None, None, None, None,
                ),
            )
            assert cursor.fetchone() == (order_event_id,)
        cursor.execute("RESET ROLE")

    repo = repository.AccountingRepository(connection, revision="task-3.3")
    evidence = repo.load_exact_fill_evidence(
        epoch_id=str(epoch_id), instrument_id="BTCUSDT-PERP.BINANCE",
        venue_trade_id="992-exit", venue_order_id="exit-venue",
    )
    assert evidence is not None
    assert evidence["strategy_id"] == "S3"
    assert evidence["client_order_id"] == "exit-client"

    # Binance trade ids are only scoped by canonical instrument.  A second
    # symbol may legally reuse the numeric id and must not make BTC ambiguous.
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "side,order_type,quantity,price,ts_event,ts_init,request_id,pool_id,"
            "epoch_id,position_side,desired_capital,desired_quantity,"
            "desired_notional,intent_config_hash) VALUES "
            "('ENTRY_INTENT','TRADER','S8','ETHUSDT-PERP.BINANCE','eth-open',"
            "'BUY','MARKET',0.1,3000,1700000000000000000,"
            "1700000000000000001,'eth-request',%s,%s,'LONG',300,0.1,300,"
            "'eth-config')",
            (pool_id, epoch_id),
        )
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,ts_event,ts_init) VALUES "
            "('FILLED','TRADER','S8-NT-001','ETHUSDT-PERP.BINANCE','eth-open',"
            "'eth-venue',1700000000000000000,1700000000000000001) RETURNING id"
        )
        eth_fill_id = cursor.fetchone()[0]
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            fill_call,
            (
                eth_fill_id, pool_key, "S8-NT-001", "eth-open",
                "ETHUSDT-PERP.BINANCE", "eth-venue", "992-exit", None, None,
                "eth-native-position", "ETHUSDT-PERP.BINANCE-LONG", "LONG",
                None, None, None, None, None, None,
            ),
        )
        assert cursor.fetchone() == (eth_fill_id,)
        cursor.execute("RESET ROLE")
    assert repo.load_exact_fill_evidence(
        epoch_id=str(epoch_id), instrument_id="BTCUSDT-PERP.BINANCE",
        venue_trade_id="992-exit", venue_order_id="exit-venue",
    )["strategy_id"] == "S3"
    assert repo.load_exact_fill_evidence(
        epoch_id=str(epoch_id), instrument_id="ETHUSDT-PERP.BINANCE",
        venue_trade_id="992-exit", venue_order_id="eth-venue",
    )["strategy_id"] == "S8"

    # A direct exit intent cannot override the immutable opening-position
    # owner.  Conflicting S8 direct evidence makes the owner ambiguous.
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "side,order_type,quantity,price,ts_event,ts_init,request_id,pool_id,"
            "epoch_id,position_side,desired_capital,desired_quantity,"
            "desired_notional,intent_config_hash) VALUES "
            "('ENTRY_INTENT','TRADER','S8','BTCUSDT-PERP.BINANCE','exit-client',"
            "'SELL','MARKET',0.01,60000,1700000000000000000,"
            "1700000000000000001,'conflict-request',%s,%s,'LONG',600,0.01,600,"
            "'conflict-config')",
            (pool_id, epoch_id),
        )
    assert repo.load_exact_fill_evidence(
        epoch_id=str(epoch_id), instrument_id="BTCUSDT-PERP.BINANCE",
        venue_trade_id="992-exit", venue_order_id="exit-venue",
    ) is None
    conflict_source = SimpleNamespace(
        income_type="REALIZED_PNL", asset="USDT", symbol="BTCUSDT",
        amount=Decimal("2"), venue_identity="conflicted-exit-income",
        raw_payload_hash="conflicted-exit-hash",
        event_time_ms=1_700_000_000_000, venue_trade_id="992-exit",
        source_event_id=92,
    )
    conflict_original = ledger.futures_income_journal_event(conflict_source)

    class ConflictRepository:
        def __init__(self): self.appended = []
        def load_journal_events(self, _epoch_id):
            return (conflict_original, *self.appended)
        def load_exact_fill_evidence(self, **kwargs):
            return repo.load_exact_fill_evidence(**kwargs)
        def append_journal_event(self, **kwargs):
            self.appended.append(kwargs["event"])

    _load("reconciliation")
    coordinator = _load("main")
    conflict_repository = ConflictRepository()
    conflict_projection = ledger.rebuild_projection((conflict_original,))
    coordinator._append_exact_fill_attributions(
        repository=conflict_repository, epoch_id=str(epoch_id),
        durable_sources=(conflict_source,), incremental=conflict_projection,
    )
    assert conflict_repository.appended == []
    assert attribution.attribution_readiness(
        (conflict_original,)
    ).authoritative_display_eligible is False

    # A present but mismatching native position id must not silently fall back
    # to the reused venue-side identity.
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,ts_event,ts_init) VALUES "
            "('FILLED','TRADER','S3-NT-001','BTCUSDT-PERP.BINANCE','stale-exit',"
            "'stale-venue',1700000000000000002,1700000000000000003) RETURNING id"
        )
        stale_fill_id = cursor.fetchone()[0]
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            fill_call,
            (
                stale_fill_id, pool_key, "S3-NT-001", "stale-exit",
                "BTCUSDT-PERP.BINANCE", "stale-venue", "994-stale", None, None,
                "different-native-position", "BTCUSDT-PERP.BINANCE-LONG", "LONG",
                None, None, None, None, None, None,
            ),
        )
        assert cursor.fetchone() == (stale_fill_id,)
        cursor.execute("RESET ROLE")
    assert repo.load_exact_fill_evidence(
        epoch_id=str(epoch_id), instrument_id="BTCUSDT-PERP.BINANCE",
        venue_trade_id="994-stale", venue_order_id="stale-venue",
    ) is None

    # Reuse of the same native side identity by a second manager makes the
    # historical exit ambiguous; attribution must fall back to HOUSE.
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "side,order_type,quantity,price,ts_event,ts_init,request_id,pool_id,"
            "epoch_id,position_side,desired_capital,desired_quantity,"
            "desired_notional,intent_config_hash) VALUES "
            "('ENTRY_INTENT','TRADER','S8','BTCUSDT-PERP.BINANCE','other-open',"
            "'BUY','MARKET',0.01,60000,1700000000000000002,"
            "1700000000000000003,'other-request',%s,%s,'LONG',600,0.01,600,"
            "'config-hash')",
            (pool_id, epoch_id),
        )
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,ts_event,ts_init) VALUES "
            "('FILLED','TRADER','S8-NT-001','BTCUSDT-PERP.BINANCE','other-open',"
            "'other-venue',1700000000000000002,1700000000000000003) RETURNING id"
        )
        other_fill_id = cursor.fetchone()[0]
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            fill_call,
            (
                other_fill_id, pool_key, "S8-NT-001", "other-open",
                "BTCUSDT-PERP.BINANCE", "other-venue", "993-other", None, None,
                "native-position-3", "BTCUSDT-PERP.BINANCE-LONG", "LONG",
                None, None, None, None, None, None,
            ),
        )
        assert cursor.fetchone() == (other_fill_id,)
        cursor.execute("RESET ROLE")
    assert repo.load_exact_fill_evidence(
        epoch_id=str(epoch_id), instrument_id="BTCUSDT-PERP.BINANCE",
        venue_trade_id="992-exit", venue_order_id="exit-venue",
    ) is None


def test_spot_buy_lot_and_sell_wac_append_zero_net_realized_attribution():
    active_ledger = _load("ledger")
    _load("attribution")
    _load("repository")
    _load("reconciliation")
    main = _load("main")

    def trade(identity, trade_id, order_id, *, buyer, quote):
        return SimpleNamespace(
            source_event_id=int(trade_id), venue_identity=identity,
            trade_id=trade_id, order_id=order_id,
            symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT",
            is_buyer=buyer, quantity=Decimal("1"),
            quote_quantity=Decimal(quote), price=Decimal(quote),
            commission=Decimal("0"), commission_asset="USDT",
            commission_quote_value=None, quote_usdt_value=None,
            event_time_ms=1_800_000_000_000 + int(trade_id),
            raw_payload_hash=f"hash-{trade_id}",
        )

    buy = trade("spot-buy", "1", "11", buyer=True, quote="10")
    sell = trade("spot-sell", "2", "12", buyer=False, quote="12")
    originals = tuple(
        event for item in (buy, sell)
        for event in active_ledger.spot_trade_journal_events(item)
    )

    class Repo:
        def __init__(self):
            self.events = list(originals)
            self.buy_calls = []
            self.sell_calls = []
        def load_journal_events(self, epoch_id): return tuple(self.events)
        def load_exact_fill_evidence(self, *, epoch_id, venue_trade_id, **_scope):
            return {
                "strategy_id": "S11", "client_order_id": f"client-{venue_trade_id}",
                "venue_order_id": "11" if venue_trade_id == "1" else "12",
                "venue_trade_id": venue_trade_id,
                "instrument_id": "BTCUSDT.BINANCE", "position_side": "BOTH",
                "order_event_id": int(venue_trade_id), "pool_id": "pool",
            }
        def record_strategy_spot_buy_lot(self, **kwargs):
            self.buy_calls.append(kwargs)
            return "lot-1"
        def consume_strategy_spot_lots(self, **kwargs):
            self.sell_calls.append(kwargs)
            return Decimal("10")
        def append_journal_event(self, *, epoch_id, source_event_id, event):
            self.events.append(event)

    repo = Repo()
    projection = active_ledger.rebuild_projection(originals)
    main._append_exact_spot_attributions(
        repository=repo, epoch_id="epoch", trades=(buy, sell),
        incremental=projection,
    )
    assert repo.buy_calls[0]["base_quantity"] == Decimal("1")
    assert repo.sell_calls[0]["base_quantity"] == Decimal("1")
    realized = next(
        event for event in repo.events
        if event.idempotency_key == "venue:spot-sell:strategy_realized"
    )
    reclassified = next(
        event for event in repo.events
        if event.reclassifies_identity == realized.idempotency_key
    )
    assert realized.amount == Decimal("2")
    assert sum((posting.amount for posting in reclassified.postings), Decimal("0")) == 0
    assert reclassified.postings[1].account_key == "S11"
    assert reclassified.postings[1].amount == Decimal("2.000")


def test_spot_strategy_lots_use_same_numeric_same_millisecond_trade_order():
    active_ledger = _load("ledger")
    _load("attribution")
    _load("repository")
    _load("reconciliation")
    main = _load("main")

    def trade(trade_id, *, buyer, quote):
        return SimpleNamespace(
            source_event_id=int(trade_id),
            venue_identity=f"binance_spot_trade:acct:BTCUSDT:{trade_id}",
            trade_id=trade_id, order_id=f"order-{trade_id}", symbol="BTCUSDT",
            base_asset="BTC", quote_asset="USDT", is_buyer=buyer,
            quantity=Decimal("1"), quote_quantity=Decimal(quote),
            price=Decimal(quote), commission=Decimal("0"),
            commission_asset="USDT", commission_quote_value=None,
            quote_usdt_value=None, event_time_ms=1_800_000_000_000,
            raw_payload_hash=f"hash-{trade_id}",
        )

    buy = trade("9", buyer=True, quote="10")
    sell = trade("10", buyer=False, quote="12")
    originals = tuple(
        event for item in (sell, buy)
        for event in active_ledger.spot_trade_journal_events(item)
    )

    class Repo:
        def __init__(self):
            self.events = list(originals)
            self.owned_cost = None

        def load_journal_events(self, _epoch_id): return tuple(self.events)

        def load_exact_fill_evidence(self, **kwargs):
            trade_id = kwargs["venue_trade_id"]
            return {
                "strategy_id": "S11", "client_order_id": f"client-{trade_id}",
                "venue_order_id": f"order-{trade_id}",
                "venue_trade_id": trade_id,
                "instrument_id": "BTCUSDT.BINANCE", "position_side": "BOTH",
                "order_event_id": int(trade_id), "pool_id": "pool",
            }

        def record_strategy_spot_buy_lot(self, **kwargs):
            self.owned_cost = kwargs["cost_amount"]
            return "lot-9"

        def consume_strategy_spot_lots(self, **_kwargs):
            assert self.owned_cost is not None
            return self.owned_cost

        def append_journal_event(self, *, epoch_id, source_event_id, event):
            self.events.append(event)

    repo = Repo()
    projection = active_ledger.rebuild_projection(originals)
    unresolved = main._append_exact_spot_attributions(
        repository=repo, epoch_id="epoch", trades=(sell, buy),
        incremental=projection,
    )

    assert unresolved == ()
    realized = next(
        event for event in repo.events
        if event.idempotency_key.endswith(":10:strategy_realized")
    )
    assert realized.amount == Decimal("2")


def test_live_spot_lot_buy_sell_is_exact_idempotent_and_same_owner_only(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(
            cursor, f"spot-lots-{__import__('uuid').uuid4().hex[:8]}", kind="SPOT",
        )
        cursor.execute("SELECT pool_key FROM accounting_pools WHERE id=%s", (pool_id,))
        pool_key = cursor.fetchone()[0]
        fill_ids = []
        for client, venue, trade, side in (
            ("buy-client", "buy-order", "101", "BUY"),
            ("sell-client", "sell-order", "102", "SELL"),
        ):
            cursor.execute(
                "INSERT INTO order_events "
                "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "side,order_type,quantity,price,ts_event,ts_init,request_id,pool_id,"
                "epoch_id,position_side,desired_capital,desired_quantity,"
                "desired_notional,intent_config_hash) VALUES "
                "('ENTRY_INTENT','TRADER','S11','BTCUSDT.BINANCE',%s,%s,'MARKET',"
                "1,10,1800000000000000000,1800000000000000001,%s,%s,%s,'BOTH',"
                "10,1,10,'hash')",
                (client, side, f"request-{trade}", pool_id, epoch_id),
            )
            cursor.execute(
                "INSERT INTO order_events "
                "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_order_id,ts_event,ts_init) VALUES "
                "('FILLED','TRADER','S11-NT-001','BTCUSDT.BINANCE',%s,%s,"
                "1800000000000000000,1800000000000000001) RETURNING id",
                (client, venue),
            )
            fill_id = cursor.fetchone()[0]
            fill_ids.append(fill_id)
            cursor.execute("SET ROLE strategy_user")
            cursor.execute(
                "SELECT public.record_strategy_fill_evidence("
                "%s,%s,%s,%s,%s,%s,%s,NULL,NULL,NULL,NULL,%s,NULL,NULL,NULL,NULL,NULL,NULL)",
                (
                    fill_id, pool_key, "S11-NT-001", client,
                    "BTCUSDT.BINANCE", venue, trade, "BOTH",
                ),
            )
            assert cursor.fetchone() == (fill_id,)
            cursor.execute("RESET ROLE")

        cursor.execute("SET ROLE accounting_ingest")
        buy_args = (
            pool_id, epoch_id, fill_ids[0], "S11", "BTCUSDT.BINANCE", "BTC",
            Decimal("1"), Decimal("10"), Decimal("0"), "USDT", "USDT",
            "buy-client", "buy-order", "101", "2026-10-28 00:00:00+00",
        )
        cursor.execute(
            "SELECT public.record_strategy_spot_buy_lot("
            + ",".join(["%s"] * 15) + ")",
            buy_args,
        )
        lot_id = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.record_strategy_spot_buy_lot("
            + ",".join(["%s"] * 15) + ")",
            buy_args,
        )
        assert cursor.fetchone() == (lot_id,)
        with pytest.raises(Exception, match="immutable evidence"):
            cursor.execute(
                "SELECT public.record_strategy_spot_buy_lot("
                + ",".join(["%s"] * 15) + ")",
                (*buy_args[:8], Decimal("0.1"), *buy_args[9:]),
            )
        with pytest.raises(Exception, match="sale-lot evidence"):
            cursor.execute(
                "SELECT public.consume_strategy_spot_lots("
                + ",".join(["%s"] * 11) + ")",
                (
                    pool_id, epoch_id, fill_ids[0], "S11",
                    "BTCUSDT.BINANCE", "BTC", Decimal("1"),
                    "buy-client", "buy-order", "101",
                    "2026-10-28 00:00:01+00",
                ),
            )
        with pytest.raises(Exception, match="buy-lot evidence"):
            cursor.execute(
                "SELECT public.record_strategy_spot_buy_lot("
                + ",".join(["%s"] * 15) + ")",
                (
                    pool_id, epoch_id, fill_ids[1], "S11",
                    "BTCUSDT.BINANCE", "BTC", Decimal("1"), Decimal("10"),
                    Decimal("0"), "USDT", "USDT", "sell-client",
                    "sell-order", "102", "2026-10-28 00:00:02+00",
                ),
            )
        sell_args = (
            pool_id, epoch_id, fill_ids[1], "S11", "BTCUSDT.BINANCE", "BTC",
            Decimal("1"), "sell-client", "sell-order", "102",
            "2026-10-28 00:01:00+00",
        )
        cursor.execute(
            "SELECT public.consume_strategy_spot_lots("
            + ",".join(["%s"] * 11) + ")",
            sell_args,
        )
        assert cursor.fetchone() == (Decimal("10.0000000000000000000000000000000000000000"),)
        cursor.execute(
            "SELECT public.consume_strategy_spot_lots("
            + ",".join(["%s"] * 11) + ")",
            sell_args,
        )
        assert cursor.fetchone()[0] == Decimal("10")
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT remaining_base_quantity,lot_state FROM strategy_inventory_lots "
            "WHERE supersedes_lot_id=%s",
            (lot_id,),
        )
        assert cursor.fetchone() == (Decimal("0E-18"), "CLOSED")


def test_spot_insufficient_owned_lots_stays_unattributed():
    active_ledger = _load("ledger")
    _load("attribution")
    _load("repository")
    _load("reconciliation")
    main = _load("main")
    trade = SimpleNamespace(
        source_event_id=2, venue_identity="unmanaged-sell", trade_id="2",
        order_id="12", symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT",
        is_buyer=False, quantity=Decimal("1"), quote_quantity=Decimal("12"),
        price=Decimal("12"), commission=Decimal("0"), commission_asset="USDT",
        commission_quote_value=None, quote_usdt_value=None,
        event_time_ms=1_800_000_000_002, raw_payload_hash="hash",
    )
    originals = active_ledger.spot_trade_journal_events(trade)

    class Repo:
        def load_journal_events(self, epoch_id): return originals
        def load_exact_fill_evidence(self, **kwargs): return {
            "strategy_id": "S11", "client_order_id": "client-2",
            "venue_order_id": "12", "venue_trade_id": "2",
            "instrument_id": "BTCUSDT.BINANCE", "position_side": "BOTH",
            "order_event_id": 2, "pool_id": "pool",
        }
        def record_strategy_spot_buy_lot(self, **kwargs): raise AssertionError
        def consume_strategy_spot_lots(self, **kwargs):
            raise RuntimeError("Spot sale exceeds proven same-owner lots")
        def append_journal_event(self, **kwargs): raise AssertionError

    projection = active_ledger.rebuild_projection(originals)
    unresolved = main._append_exact_spot_attributions(
        repository=Repo(), epoch_id="epoch", trades=(trade,),
        incremental=projection,
    )
    assert unresolved == ("unmanaged-sell",)
    assert all(
        projection.balance(
            "STRATEGY", "S11", component, "USDT", "USDT",
        ) == 0
        for component in ("TRADE_REALIZED_PNL", "COMMISSION")
    )


def test_spot_quote_fees_are_direct_and_not_double_counted_in_lot_pnl():
    active_ledger = _load("ledger")
    _load("attribution")
    _load("repository")
    _load("reconciliation")
    main = _load("main")

    def trade(identity, trade_id, order_id, *, buyer, quote):
        return SimpleNamespace(
            source_event_id=int(trade_id), venue_identity=identity,
            trade_id=trade_id, order_id=order_id,
            symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT",
            is_buyer=buyer, quantity=Decimal("1"),
            quote_quantity=Decimal(quote), price=Decimal(quote),
            commission=Decimal("1"), commission_asset="USDT",
            commission_quote_value=None, quote_usdt_value=None,
            event_time_ms=1_800_000_000_000 + int(trade_id),
            raw_payload_hash=f"hash-{trade_id}",
        )

    buy = trade("spot-buy-fee", "31", "41", buyer=True, quote="10")
    sell = trade("spot-sell-fee", "32", "42", buyer=False, quote="12")
    originals = tuple(
        event for item in (buy, sell)
        for event in active_ledger.spot_trade_journal_events(item)
    )

    class Repo:
        def __init__(self):
            self.events = list(originals)
            self.buy_cost = None
        def load_journal_events(self, epoch_id): return tuple(self.events)
        def load_exact_fill_evidence(self, *, epoch_id, venue_trade_id, **_scope):
            return {
                "strategy_id": "S11", "client_order_id": f"client-{venue_trade_id}",
                "venue_order_id": "41" if venue_trade_id == "31" else "42",
                "venue_trade_id": venue_trade_id,
                "instrument_id": "BTCUSDT.BINANCE", "position_side": "BOTH",
                "order_event_id": int(venue_trade_id), "pool_id": "pool",
            }
        def record_strategy_spot_buy_lot(self, **kwargs):
            self.buy_cost = kwargs["cost_amount"]
            return "lot-fee"
        def consume_strategy_spot_lots(self, **kwargs):
            return self.buy_cost
        def append_journal_event(self, *, epoch_id, source_event_id, event):
            self.events.append(event)

    repo = Repo()
    projection = active_ledger.rebuild_projection(originals)
    main._append_exact_spot_attributions(
        repository=repo, epoch_id="epoch", trades=(buy, sell),
        incremental=projection,
    )

    assert repo.buy_cost == Decimal("10")
    assert projection.balance(
        "STRATEGY", "S11", "TRADE_REALIZED_PNL", "USDT", "USDT",
    ) == Decimal("2.000")
    assert projection.balance(
        "STRATEGY", "S11", "COMMISSION", "USDT", "USDT",
    ) == Decimal("-2.000")
    assert sum(projection.balances.values(), Decimal("0")) == sum(
        (event.amount for event in originals), Decimal("0")
    ) + Decimal("2")


@pytest.mark.parametrize(
    ("base_asset", "quote_asset", "price", "quote_quantity", "quote_value",
     "commission_asset", "commission", "expected_cost", "expected_fee"),
    (
        ("BTC", "USDT", "10", "10", None, "BTC", "0.1", "9", "-1"),
        ("ETH", "BTC", "0.1", "0.1", "10", "BTC", "0.01", "10", "-1"),
    ),
)
def test_spot_non_usdt_direct_fee_uses_exact_trade_valuation(
    base_asset, quote_asset, price, quote_quantity, quote_value,
    commission_asset, commission, expected_cost, expected_fee,
):
    active_ledger = _load("ledger")
    _load("attribution")
    _load("repository")
    _load("reconciliation")
    main = _load("main")
    trade = SimpleNamespace(
        source_event_id=71, venue_identity="spot-valued-fee", trade_id="71",
        order_id="81", symbol=f"{base_asset}{quote_asset}",
        base_asset=base_asset, quote_asset=quote_asset, is_buyer=True,
        quantity=Decimal("1"), quote_quantity=Decimal(quote_quantity),
        price=Decimal(price), commission=Decimal(commission),
        commission_asset=commission_asset,
        commission_quote_value=None,
        commission_valuation_time_ms=None, commission_valuation_hash=None,
        quote_usdt_value=(Decimal(quote_value) if quote_value else None),
        quote_valuation_time_ms=1_800_000_000_071,
        quote_valuation_hash="quote-hash" if quote_value else None,
        event_time_ms=1_800_000_000_071, raw_payload_hash="trade-hash",
    )
    originals = active_ledger.spot_trade_journal_events(
        trade,
        quote_disposal_pnl=(
            Decimal("0") if quote_asset != "USDT" else None
        ),
    )

    class Repo:
        def __init__(self):
            self.events = list(originals)
            self.buy = None
        def load_journal_events(self, epoch_id): return tuple(self.events)
        def load_exact_fill_evidence(self, **kwargs): return {
            "strategy_id": "S11", "client_order_id": "client-71",
            "venue_order_id": "81", "venue_trade_id": "71",
            "instrument_id": f"{base_asset}{quote_asset}.BINANCE",
            "position_side": "BOTH", "order_event_id": 71, "pool_id": "pool",
        }
        def record_strategy_spot_buy_lot(self, **kwargs):
            self.buy = kwargs
            return "lot-71"
        def consume_strategy_spot_lots(self, **kwargs): raise AssertionError
        def append_journal_event(self, *, epoch_id, source_event_id, event):
            self.events.append(event)

    repo = Repo()
    projection = active_ledger.rebuild_projection(originals)
    unresolved = main._append_exact_spot_attributions(
        repository=repo, epoch_id="epoch", trades=(trade,), incremental=projection,
    )
    assert unresolved == ()
    assert repo.buy["cost_amount"] == Decimal(expected_cost)
    assert projection.balance(
        "STRATEGY", "S11", "COMMISSION", "USDT", "USDT",
    ) == Decimal(expected_fee).quantize(Decimal("0.001"))
    readiness = attribution.attribution_readiness(repo.events)
    assert readiness.authoritative_display_eligible is True
    assert readiness.block_reason is None


def test_exact_non_usdt_fee_value_resolves_native_fee_without_double_counting():
    trade = SimpleNamespace(
        venue_identity="spot-valued-native-fee", base_asset="BTC",
        quote_asset="USDT", is_buyer=True, quantity=Decimal("1"),
        quote_quantity=Decimal("10"), price=Decimal("10"),
        commission=Decimal("0.1"), commission_asset="BTC",
        commission_quote_value=None, commission_valuation_time_ms=None,
        commission_valuation_hash=None, quote_usdt_value=None,
        quote_valuation_time_ms=None, quote_valuation_hash=None,
        event_time_ms=1_800_000_000_071, raw_payload_hash="trade-hash",
    )
    originals = ledger.spot_trade_journal_events(trade)
    native_fee = next(
        event for event in originals if event.idempotency_key.endswith(":fee")
    )
    fee_value = next(
        event for event in originals if event.idempotency_key.endswith(":fee_value")
    )
    reclassified = attribution.attribute_spot_economic_event(
        fee_value, strategy_id="S11",
    )

    projection = ledger.rebuild_projection((*originals, reclassified))
    assert projection.balance(
        "STRATEGY", "S11", "COMMISSION", "USDT", "USDT",
    ) == Decimal("-1.000")
    assert projection.balance(
        "HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "USDT", "BTC",
    ) == Decimal("-0.1")
    assert attribution.attribution_readiness(
        (*originals, reclassified)
    ).authoritative_display_eligible is True
    assert attribution.attribution_readiness((native_fee,)).authoritative_display_eligible is False


def test_repository_atomically_compensates_attributed_root_pair(
    accounting_journal_pg,  # noqa: F811
) -> None:
    active_ledger = _load("ledger")
    active_attribution = _load("attribution")
    active_repository = _load("repository")
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(
            cursor, f"atomic-correction-{__import__('uuid').uuid4().hex[:8]}",
        )
        source_id = _venue_event(
            cursor, pool_id, epoch_id, "atomic-correction", "REALIZED_PNL", "2",
        )
        _append(
            cursor, epoch_id, source_id, "TRADE_REALIZED_PNL", "2",
            [_posting(
                "HOUSE", "HOUSE/UNATTRIBUTED", "TRADE_REALIZED_PNL", "2",
            )],
            key="venue:atomic-correction",
        )
    repo = active_repository.AccountingRepository(connection, revision="task-3.3")
    original = next(
        event for event in repo.load_journal_events(str(epoch_id))
        if event.idempotency_key == "venue:atomic-correction"
    )
    reclassified = active_attribution.attribute_fill(
        original, venue_trade_id="atomic-correction",
        evidence=active_attribution.FillEvidence(
            strategy_id="S3", client_order_id="client", venue_order_id="order",
            venue_trade_id="atomic-correction", instrument_id="BTC",
            position_side="LONG",
        ),
    )
    repo.append_journal_event(
        epoch_id=str(epoch_id), source_event_id=None, event=reclassified,
    )
    inverse, root_correction = active_ledger.compensate_attributed_event(
        original, reclassified, identity="atomic-pair",
        event_time_ms=int(datetime(2026, 10, 28, tzinfo=timezone.utc).timestamp() * 1000),
    )
    with pytest.raises(Exception, match="equal effective state"):
        repo.append_journal_event(
            epoch_id=str(epoch_id), source_event_id=None, event=inverse,
        )
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE strategy_user")
    try:
        with pytest.raises(Exception, match="permission denied"):
            repo.compensate_attributed_event(
                epoch_id=str(epoch_id), inverse=inverse,
                root_correction=root_correction,
            )
    finally:
        with connection.cursor() as cursor:
            cursor.execute("RESET ROLE")
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE accounting_ingest")
    try:
        invalid_root = replace(
            root_correction,
            amount=Decimal("-1"),
            postings=(replace(
                root_correction.postings[0], amount=Decimal("-1"),
            ),),
        )
        with pytest.raises(Exception):
            repo.compensate_attributed_event(
                epoch_id=str(epoch_id), inverse=inverse,
                root_correction=invalid_root,
            )
        pair_ids = repo.compensate_attributed_event(
            epoch_id=str(epoch_id), inverse=inverse,
            root_correction=root_correction,
        )
        assert repo.compensate_attributed_event(
            epoch_id=str(epoch_id), inverse=inverse,
            root_correction=root_correction,
        ) == pair_ids

        restore_attribution = active_ledger.compensate_event(
            inverse, identity="atomic-pair:restore-attribution",
            event_time_ms=inverse.event_time_ms + 1,
        )
        restore_root = active_ledger.compensate_event(
            root_correction, identity="atomic-pair:restore-root",
            event_time_ms=root_correction.event_time_ms + 1,
        )
        invalid_restore_root = replace(
            restore_root,
            amount=Decimal("1"),
            postings=(replace(
                restore_root.postings[0], amount=Decimal("1"),
            ),),
        )
        with pytest.raises(Exception):
            repo.compensate_attributed_event(
                epoch_id=str(epoch_id), inverse=restore_attribution,
                root_correction=invalid_restore_root,
            )
        restore_ids = repo.compensate_attributed_event(
            epoch_id=str(epoch_id), inverse=restore_attribution,
            root_correction=restore_root,
        )
        assert repo.compensate_attributed_event(
            epoch_id=str(epoch_id), inverse=restore_attribution,
            root_correction=restore_root,
        ) == restore_ids
    finally:
        with connection.cursor() as cursor:
            cursor.execute("RESET ROLE")
    assert len(pair_ids) == 2
    assert len(restore_ids) == 2
    rebuilt = active_ledger.rebuild_projection(repo.load_journal_events(str(epoch_id)))
    assert rebuilt.balances
    assert rebuilt.balance(
        "STRATEGY", "S3", "TRADE_REALIZED_PNL", "USDT", "USDT",
    ) == Decimal("2")
    assert rebuilt.balance(
        "HOUSE", "HOUSE/UNATTRIBUTED", "TRADE_REALIZED_PNL", "USDT", "USDT",
    ) == 0


@pytest.mark.parametrize(
    ("lot_quantities", "lot_costs", "sale_quantity", "expected_cost"),
    (
        (("0.1", "0.1", "0.1"), ("1", "1", "1"), "0.1", "1"),
        (
            ("0.000000000000000006", "0.000000000000000006",
             "0.000000000000000006", "0.000000000000000001"),
            ("0.000000000000000006", "0.000000000000000012",
             "0.000000000000000018", "0.000000000000000100"),
            "0.000000000000000017", "0.000000000000000122",
        ),
        (
            ("0.000000000000000003", "0.000000000000000003",
             "0.000000000000000003", "0.000000000000000001"),
            ("0.000000000000000001", "0.000000000000000001", "0", "0"),
            "0.000000000000000010", "0.000000000000000002",
        ),
        (
            ("0.000000000000000003", "0.000000000000000003",
             "0.000000000000000003", "0.000000000000000003"),
            ("0.000000000000000001", "0.000000000000000001", "0", "0"),
            "0.000000000000000001", "0",
        ),
    ),
)
def test_live_spot_multi_lot_sale_assigns_18dp_residual_within_capacity(
    lot_quantities, lot_costs, sale_quantity, expected_cost,
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(
            cursor, f"spot-three-lots-{__import__('uuid').uuid4().hex[:8]}",
            kind="SPOT",
        )
        cursor.execute("SELECT pool_key FROM accounting_pools WHERE id=%s", (pool_id,))
        pool_key = cursor.fetchone()[0]
        fills = []
        sides = ("BUY",) * len(lot_quantities) + ("SELL",)
        for index, side in enumerate(sides, start=1):
            client = f"three-lot-{side.lower()}-{index}"
            venue = f"three-lot-order-{index}"
            trade = f"three-lot-trade-{index}"
            quantity = Decimal(
                lot_quantities[index - 1]
                if side == "BUY" else sale_quantity
            )
            cursor.execute(
                "INSERT INTO order_events "
                "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "side,order_type,quantity,price,ts_event,ts_init,request_id,pool_id,"
                "epoch_id,position_side,desired_capital,desired_quantity,"
                "desired_notional,intent_config_hash) VALUES "
                "('ENTRY_INTENT','TRADER','S11','BTCUSDT.BINANCE',%s,%s,'MARKET',"
                "%s,10,1800000000000000000,1800000000000000001,%s,%s,%s,'BOTH',"
                "1,%s,1,'hash')",
                (client, side, quantity, f"three-lot-request-{index}", pool_id,
                 epoch_id, quantity),
            )
            cursor.execute(
                "INSERT INTO order_events "
                "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_order_id,ts_event,ts_init) VALUES "
                "('FILLED','TRADER','S11-NT-001','BTCUSDT.BINANCE',%s,%s,"
                "1800000000000000000,1800000000000000001) RETURNING id",
                (client, venue),
            )
            fill_id = cursor.fetchone()[0]
            cursor.execute("SET ROLE strategy_user")
            cursor.execute(
                "SELECT public.record_strategy_fill_evidence("
                "%s,%s,%s,%s,%s,%s,%s,NULL,NULL,NULL,NULL,%s,NULL,NULL,NULL,NULL,NULL,NULL)",
                (fill_id, pool_key, "S11-NT-001", client, "BTCUSDT.BINANCE",
                 venue, trade, "BOTH"),
            )
            cursor.execute("RESET ROLE")
            fills.append((fill_id, client, venue, trade))
        cursor.execute("SET ROLE accounting_ingest")
        for index, (fill_id, client, venue, trade) in enumerate(fills[:-1]):
            cursor.execute(
                "SELECT public.record_strategy_spot_buy_lot(" + ",".join(["%s"] * 15) + ")",
                (pool_id, epoch_id, fill_id, "S11", "BTCUSDT.BINANCE", "BTC",
                 Decimal(lot_quantities[index]), Decimal(lot_costs[index]),
                 Decimal("0"), "USDT", "USDT",
                 client, venue, trade, f"2026-10-28 00:00:0{index}+00"),
            )
        sell_id, sell_client, sell_venue, sell_trade = fills[-1]
        cursor.execute(
            "SELECT public.consume_strategy_spot_lots(" + ",".join(["%s"] * 11) + ")",
            (pool_id, epoch_id, sell_id, "S11", "BTCUSDT.BINANCE", "BTC",
             Decimal(sale_quantity), sell_client, sell_venue, sell_trade,
             "2026-10-28 00:01:00+00"),
        )
        assert cursor.fetchone()[0] == Decimal(expected_cost)
        cursor.execute(
            "SELECT public.consume_strategy_spot_lots(" + ",".join(["%s"] * 11) + ")",
            (pool_id, epoch_id, sell_id, "S11", "BTCUSDT.BINANCE", "BTC",
             Decimal(sale_quantity), sell_client, sell_venue, sell_trade,
             "2026-10-28 00:01:00+00"),
        )
        assert cursor.fetchone()[0] == Decimal(expected_cost)
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT sum(predecessor.remaining_base_quantity-successor.remaining_base_quantity),"
            "sum(successor.remaining_cost_amount),sum(successor.consumed_cost_amount) "
            "FROM strategy_inventory_lots successor JOIN strategy_inventory_lots predecessor "
            "ON predecessor.lot_id=successor.supersedes_lot_id "
            "WHERE successor.trade_id LIKE %s",
            (sell_trade + ":%",),
        )
        consumed_quantity, remaining_cost, consumed_cost = cursor.fetchone()
        assert consumed_quantity == Decimal(sale_quantity)
        assert consumed_cost == Decimal(expected_cost)
        assert remaining_cost == (
            sum((Decimal(value) for value in lot_costs), Decimal("0"))
            - Decimal(expected_cost)
        )


def test_live_spot_siblings_realized_and_fee_reclassify_from_one_source(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(
            cursor, f"spot-sibling-{__import__('uuid').uuid4().hex[:8]}", kind="SPOT",
        )
        source_id = _venue_event(
            cursor, pool_id, epoch_id, "spot-e2e", "SPOT_TRADE", "-1", asset="BTC",
        )
        cursor.execute("SET ROLE accounting_ingest")
        _append(
            cursor, epoch_id, source_id, "UNATTRIBUTED", "-1",
            [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "UNATTRIBUTED", "-1", asset="BTC")],
            key="venue:spot-e2e:base", asset="BTC",
        )
        _append(
            cursor, epoch_id, None, "UNATTRIBUTED", "12",
            [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "UNATTRIBUTED", "12")],
            key="venue:spot-e2e:quote",
        )
        fee_id = _append(
            cursor, epoch_id, None, "COMMISSION", "-1",
            [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "-1")],
            key="venue:spot-e2e:fee_value",
        )
        realized_id = _append(
            cursor, epoch_id, None, "TRADE_REALIZED_PNL", "2",
            [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "TRADE_REALIZED_PNL", "2")],
            key="venue:spot-e2e:strategy_realized",
        )
        for original_id, key, component, amount in (
            (fee_id, "attribution:venue:spot-e2e:fee_value", "COMMISSION", "-1"),
            (realized_id, "attribution:venue:spot-e2e:strategy_realized", "TRADE_REALIZED_PNL", "2"),
        ):
            postings = [
                _posting("HOUSE", "HOUSE/UNATTRIBUTED", component, str(-Decimal(amount))),
                _posting("STRATEGY", "S11", component, amount),
            ]
            cursor.execute(
                "SELECT public.append_strategy_attribution_event(%s,%s,%s,%s::jsonb)",
                (epoch_id, original_id, key, json.dumps(postings)),
            )
            assert cursor.fetchone()[0] is not None
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*) FROM accounting_journal_events "
            "WHERE epoch_id=%s AND source_evidence_event_id=%s",
            (epoch_id, source_id),
        )
        assert cursor.fetchone() == (3,)
        cursor.execute(
            "SELECT component,sum(amount) FROM accounting_postings "
            "WHERE epoch_id=%s AND account_scope='STRATEGY' AND account_key='S11' "
            "GROUP BY component ORDER BY component",
            (epoch_id,),
        )
        assert cursor.fetchall() == [
            ("COMMISSION", Decimal("-1.000000000000000000")),
            ("TRADE_REALIZED_PNL", Decimal("2.000000000000000000")),
        ]
