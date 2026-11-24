from __future__ import annotations

import importlib.util
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.accounting.test_012_accounting_journal import (
    _pool_epoch,
    accounting_journal_pg,  # noqa: F401
)


ROOT = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "ops/accounting-coordinator" / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


ledger = _load("ledger")
attribution = _load("attribution")


def _funding(amount: str):
    return ledger.JournalEvent(
        idempotency_key="venue:funding-1", event_type="FUNDING",
        currency="USDT", asset="USDT", amount=Decimal(amount),
        event_time_ms=1_700_000_000_000,
        source_identity="funding-income-1", source_payload_hash="hash",
        postings=(ledger.Posting(
            "HOUSE", "HOUSE/UNATTRIBUTED", "FUNDING", Decimal(amount),
            "USDT", "USDT",
        ),),
    )


def test_signed_long_short_exposure_drives_funding_and_preserves_exact_residual():
    original = _funding("-0.0004")
    legs = (
        attribution.FundingLeg("S3", "LONG", Decimal("0.01")),
        attribution.FundingLeg("S8", "SHORT", Decimal("-0.006")),
    )
    event = attribution.attribute_funding(
        original, legs=legs, funding_rate=Decimal("0.0001"),
    )
    # Signed income implies a common mark of 1000 exactly.
    assert [posting.amount for posting in event.postings] == [
        Decimal("0.0004"), Decimal("-0.001"), Decimal("0.000"), Decimal("0.0006")
    ]
    assert event.postings[-1].account_key == "HOUSE/ROUNDING"
    assert sum((p.amount for p in event.postings), Decimal("0")) == 0


def test_funding_quantization_residual_at_exact_threshold_remains_unattributed():
    original = _funding("-0.0018")
    legs = (
        attribution.FundingLeg("S3", "LONG", Decimal("0.5")),
        attribution.FundingLeg("S8", "LONG", Decimal("0.5")),
    )
    with pytest.raises(attribution.AttributionUnavailable, match="0.001"):
        attribution.attribute_funding(
            original, legs=legs, funding_rate=Decimal("0.1"),
        )


def test_unsigned_or_side_inconsistent_funding_leg_is_rejected():
    with pytest.raises(attribution.AttributionUnavailable, match="signed"):
        attribution.attribute_funding(
            _funding("1"),
            legs=(attribution.FundingLeg(
                "S8", "SHORT", Decimal("0.01")
            ),),
            funding_rate=Decimal("0.1"),
        )


def test_funding_replay_is_one_linked_zero_net_event():
    original = _funding("-1.2345")
    legs = (
        attribution.FundingLeg("S3", "LONG", Decimal("1")),
    )
    event = attribution.attribute_funding(
        original, legs=legs, funding_rate=Decimal("0.1"),
    )
    projection = ledger.LedgerProjection()
    assert projection.apply(original) is True
    assert projection.apply(event) is True
    assert projection.apply(event) is False
    assert event.amount == 0
    assert event.reclassifies_identity == original.idempotency_key
    assert projection.balance("HOUSE", "HOUSE/UNATTRIBUTED", "FUNDING", "USDT", "USDT") == 0
    assert projection.balance("STRATEGY", "S3", "FUNDING", "USDT", "USDT") == Decimal("-1.234")
    assert projection.balance("HOUSE", "HOUSE/ROUNDING", "ROUNDING", "USDT", "USDT") == Decimal("-0.0005")


def test_pg_writer_protected_funding_evidence_is_exact_and_fail_open():
    from nui.sdk.pg_trade_writer import (
        record_strategy_funding_adjustment,
        record_strategy_funding_evidence,
    )

    class Cursor:
        def __init__(self, connection):
            self.connection = connection

        def __enter__(self): return self
        def __exit__(self, *_): return False
        def execute(self, sql, params): self.connection.call = (sql, params)
        def fetchone(self): return (41,)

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
    values = {
        "position_id": "BTCUSDT-PERP.BINANCE-LONG",
        "strategy_id": "S3-NT-001",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "position_side": "LONG",
        "signed_quantity": Decimal("0.01"),
        "funding_timestamp_ns": 1_800_000_000_000_000_000,
        "observed_at_ns": 1_800_000_000_000_000_123,
        "expected_leg_count": 1,
        "margin_type": "ISOLATED",
        "evidence_source": "BINANCE_ACCOUNT_UPDATE_FUNDING_FEE",
    }
    assert record_strategy_funding_evidence(connection, **values) is True
    assert "public.record_strategy_funding_evidence" in connection.call[0]
    assert connection.call[1][4] == Decimal("0.01")
    assert connection.commits == 1

    invalid = dict(values, signed_quantity=0.01)
    assert record_strategy_funding_evidence(connection, **invalid) is False
    invalid = dict(values, funding_timestamp_ns=True)
    assert record_strategy_funding_evidence(connection, **invalid) is False

    adjustment = {
        "position_id": values["position_id"],
        "strategy_id": values["strategy_id"],
        "instrument_id": values["instrument_id"],
        "pnl_change": Decimal("-0.12345678"),
        "cumulative_pnl": None,
        "funding_timestamp_ns": values["funding_timestamp_ns"],
        "observed_at_ns": values["observed_at_ns"],
    }
    assert record_strategy_funding_adjustment(connection, **adjustment) is True
    assert "public.record_strategy_funding_adjustment" in connection.call[0]
    assert connection.call[1][3] == Decimal("-0.12345678")
    assert connection.call[1][4] is None
    assert record_strategy_funding_adjustment(
        connection, **dict(adjustment, pnl_change=-0.12345678)
    ) is False


def test_repository_loads_only_exact_timestamp_symbol_and_unambiguous_owner():
    repository = _load("repository")

    class Cursor:
        def __init__(self, connection): self.connection = connection
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def execute(self, sql, params):
            self.connection.sql = " ".join(sql.split())
            self.connection.params = params
        def fetchall(self): return self.connection.rows

    class Connection:
        def __init__(self):
            self.rows = [(
                41, "BTCUSDT-PERP.BINANCE-LONG", "S3-NT-001",
                "BTCUSDT-PERP.BINANCE", None, "LONG",
                Decimal("0.01"), 1_800_000_000_000_000_000,
                1, "ISOLATED", "BINANCE_ACCOUNT_UPDATE_FUNDING_FEE", ["S3"],
            )]
        def cursor(self): return Cursor(self)

    connection = Connection()
    repo = repository.AccountingRepository(connection, revision="task-3.3")
    legs = repo.load_exact_funding_legs(
        epoch_id="epoch-3", symbol="BTCUSDT",
        event_time_ms=1_800_000_000_000,
    )
    assert legs == ({
        "strategy_id": "S3", "position_side": "LONG",
        "signed_quantity": Decimal("0.01"),
    },)
    assert "opening_fill.position_id = funding.position_id" in connection.sql
    assert "expected_leg_count" in connection.sql
    assert connection.params == (
        "epoch-3", 1_800_000_000_000_000_000,
    )

    incomplete = list(connection.rows[0])
    incomplete[8] = 2
    connection.rows[0] = tuple(incomplete)
    assert repo.load_exact_funding_legs(
        epoch_id="epoch-3", symbol="BTCUSDT",
        event_time_ms=1_800_000_000_000,
    ) is None
    incomplete[8] = 1
    connection.rows[0] = tuple(incomplete)

    quote_mismatch = list(connection.rows[0])
    quote_mismatch[3] = "BTCUSDC-PERP.BINANCE"
    connection.rows[0] = tuple(quote_mismatch)
    assert repo.load_exact_funding_legs(
        epoch_id="epoch-3", symbol="BTCUSDT",
        event_time_ms=1_800_000_000_000,
    ) is None

    connection.rows[0] = (*connection.rows[0][:-1], ["S3", "S8"])
    assert repo.load_exact_funding_legs(
        epoch_id="epoch-3", symbol="BTCUSDT",
        event_time_ms=1_800_000_000_000,
    ) is None


def test_repository_funding_rate_backfill_is_durable_exact_and_bounded():
    repository = _load("repository")

    class Cursor:
        def __init__(self, connection): self.connection = connection
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def execute(self, sql, params):
            self.connection.sql = " ".join(sql.split())
            self.connection.params = params
        def fetchall(self):
            return [
                ("BTCUSDT", 1_800_000_000_000),
                ("BTCUSDT", 1_800_000_000_000),
                ("ETHUSDT", 1_800_000_000_001),
            ]

    class Connection:
        def cursor(self): return Cursor(self)

    connection = Connection()
    repo = repository.AccountingRepository(connection, revision="task-3.3")
    assert repo.load_unresolved_funding_rate_requests(
        "epoch-3", limit=100,
    ) == (
        ("BTCUSDT", 1_800_000_000_000),
        ("ETHUSDT", 1_800_000_000_001),
    )
    assert "not exists" in connection.sql.lower()
    assert "rate.event_time=income.event_time" in connection.sql
    assert "limit %s" in connection.sql.lower()
    assert connection.params == (
        "epoch-3", "binance_fapi_v1_income",
        "binance_fapi_v1_funding_rate", 100,
    )
    with pytest.raises(ValueError, match="between 1 and 1000"):
        repo.load_unresolved_funding_rate_requests("epoch-3", limit=1001)


def test_coordinator_appends_funding_only_from_exact_signed_leg_snapshot():
    active_ledger = _load("ledger")
    _load("attribution")
    _load("repository")
    _load("reconciliation")
    main = _load("main")
    source = SimpleNamespace(
        income_type="FUNDING_FEE", asset="USDT", symbol="BTCUSDT",
        amount=Decimal("-0.0504"), venue_identity="funding-41",
        raw_payload_hash="hash", event_time_ms=1_800_000_000_000,
        venue_trade_id=None, source_event_id=41,
    )
    original = active_ledger.futures_income_journal_event(source)

    class Repo:
        def __init__(self): self.appended = []
        def load_journal_events(self, epoch_id): return (original, *self.appended)
        def load_exact_funding_legs(self, **kwargs):
            assert kwargs == {
                "epoch_id": "epoch-3", "symbol": "BTCUSDT",
                "event_time_ms": 1_800_000_000_000,
            }
            return ({
                "strategy_id": "S3", "position_side": "LONG",
                "signed_quantity": Decimal("0.01"),
            },)
        def load_exact_funding_rate(self, **kwargs):
            assert kwargs == {
                "epoch_id": "epoch-3", "symbol": "BTCUSDT",
                "event_time_ms": 1_800_000_000_000,
            }
            return Decimal("0.0001")
        def append_journal_event(self, *, epoch_id, source_event_id, event):
            assert source_event_id is None
            self.appended.append(event)

    repo = Repo()
    projection = active_ledger.rebuild_projection((original,))
    main._append_exact_funding_attributions(
        repository=repo, epoch_id="epoch-3", durable_sources=(source,),
        incremental=projection,
    )
    assert len(repo.appended) == 1
    assert repo.appended[0].postings[1].amount == Decimal("-0.050")
    assert repo.appended[0].postings[2].account_key == "HOUSE/ROUNDING"
    assert repo.appended[0].postings[2].amount == Decimal("-0.0004")


def test_live_repository_correlates_funding_leg_to_exact_opening_owner(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    repository = _load("repository")
    pool_key = "funding-owner-attribution"
    ts_event = 1_810_000_000_000_000_000
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "side,order_type,quantity,price,ts_event,ts_init,request_id,pool_id,"
            "epoch_id,position_side,desired_capital,desired_quantity,"
            "desired_notional,intent_config_hash) VALUES "
            "('ENTRY_INTENT','TRADER','S3','BTCUSDT-PERP.BINANCE','fund-open',"
            "'BUY','MARKET',0.01,50000,%s,%s,'fund-request',%s,%s,'LONG',"
            "500,0.01,500,'config-hash')",
            (ts_event, ts_event + 1, pool_id, epoch_id),
        )
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,ts_event,ts_init) VALUES "
            "('FILLED','TRADER','S3-NT-001','BTCUSDT-PERP.BINANCE','fund-open',"
            "'fund-venue',%s,%s) RETURNING id",
            (ts_event, ts_event + 1),
        )
        fill_id = cursor.fetchone()[0]
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.record_strategy_fill_evidence("
            "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                fill_id, pool_key, "S3-NT-001", "fund-open",
                "BTCUSDT-PERP.BINANCE", "fund-venue", "fund-trade", None, None,
                "BTCUSDT-PERP.BINANCE-LONG", "BTCUSDT-PERP.BINANCE-LONG",
                "LONG", None, None, None, None, None, None,
            ),
        )
        assert cursor.fetchone() == (fill_id,)
        cursor.execute(
            "SELECT public.record_strategy_funding_evidence("
            "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                "BTCUSDT-PERP.BINANCE-LONG", "S3-NT-001",
                "BTCUSDT-PERP.BINANCE", "LONG", Decimal("0.01"),
                ts_event, ts_event + 1, 1, "ISOLATED",
                "BINANCE_ACCOUNT_UPDATE_FUNDING_FEE",
            ),
        )
        assert cursor.fetchone()[0] > 0
        cursor.execute("RESET ROLE")

    repo = repository.AccountingRepository(connection, revision="task-3.3")
    assert repo.load_exact_funding_legs(
        epoch_id=str(epoch_id), symbol="BTCUSDT",
        event_time_ms=ts_event // 1_000_000,
    ) == ({
        "strategy_id": "S3", "position_side": "LONG",
        "signed_quantity": Decimal("0.010000000000000000"),
    },)
    from nui.sdk.accounting_types import FuturesFundingRateEvent
    rate = FuturesFundingRateEvent(
        source="binance_fapi_v1_funding_rate", symbol="BTCUSDT",
        venue_identity=f"binance_futures_funding_rate:BTCUSDT:{ts_event // 1_000_000}",
        event_time_ms=ts_event // 1_000_000,
        fetched_at_ms=ts_event // 1_000_000 + 1,
        funding_rate=Decimal("0.0001"), raw_payload_hash="rate-hash",
    )
    repo.persist_funding_rate_batch(
        pool_id=str(pool_id), epoch_id=str(epoch_id), events=(rate,),
    )
    repo.persist_funding_rate_batch(
        pool_id=str(pool_id), epoch_id=str(epoch_id), events=(rate,),
    )
    assert repo.load_exact_funding_rate(
        epoch_id=str(epoch_id), symbol="BTCUSDT",
        event_time_ms=ts_event // 1_000_000,
    ) == Decimal("0.000100000000000000")
