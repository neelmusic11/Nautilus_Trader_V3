"""Static/concurrency safety contract for revision 016.

The disposable PostgreSQL behavior is exercised by the revision test module;
this file keeps the lock/lifecycle protocol independently visible to the
Phase-4 release lane.
"""
from pathlib import Path
import copy
import json
import re
from types import SimpleNamespace

from decimal import Decimal
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import time
import uuid

import pytest

from nui.sdk import venue_binance
from nui.sdk.accounting_types import (
    FuturesAccountObservation,
    SignedFuturesPositionEvidence,
    SignedOpenOrderEvidence,
)
from tests.accounting.test_012_accounting_journal import (
    _mapped_port,
    _pool_epoch,
    _snapshot as _journal_snapshot,
    accounting_journal_pg,  # noqa: F401
)
from tests.accounting.test_observation_coordinator import (
    repository as coordinator_repository,
)
from tests.accounting.test_capital_transfers_atomic import (
    _append,
    _fixed_allocation,
    _posting,
)


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "alembic/versions/016_fixed_capital_reservations.py"
_UNSET = object()


def _snapshot(cursor, pool_id, epoch_id, identity, *, raw_payload=_UNSET, **kwargs):
    if raw_payload is _UNSET:
        raw_payload = {"open_orders": [], "positions": []}
    return _journal_snapshot(
        cursor, pool_id, epoch_id, identity, raw_payload=raw_payload, **kwargs,
    )


def _reconcile(
    cursor, epoch_id, snapshot_id, *, expected="10", observed="10",
    source_fresh_at="2026-10-28 00:00:01+00", asset="USDT",
    entry_authorization=True, status="HEALTHY", evidence_watermark=None,
):
    cursor.execute(
        "SELECT p.id,p.pool_kind,e.cutoff_at,e.baseline_wallet,"
        "s.wallet_balance,s.raw_payload_hash "
        "FROM accounting_epochs e JOIN accounting_pools p ON p.id=e.pool_id "
        "JOIN venue_account_snapshots s ON s.id=%s AND s.epoch_id=e.id "
        "WHERE e.id=%s",
        (snapshot_id, epoch_id),
    )
    pool_id, pool_kind, cutoff_at, baseline, signed_wallet, signed_hash = (
        cursor.fetchone()
    )
    evidence_watermark = evidence_watermark or signed_hash
    if pool_kind == "SPOT":
        cursor.execute("SET ROLE accounting_ingest")
        cursor.execute(
            "SELECT public.record_spot_account_reconciliation_run("
            "%s,'USDT',%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                epoch_id, asset, snapshot_id, Decimal(expected), Decimal(observed),
                source_fresh_at, evidence_watermark, status, entry_authorization,
            ),
        )
        value = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        return value

    assert Decimal(observed) == Decimal(signed_wallet)
    if baseline is None:
        cursor.execute(
            "SELECT COALESCE(sum(amount) FILTER(WHERE event_type<>"
            "'OPENING_ALLOCATION' AND currency='USDT' AND asset='USDT'),0) "
            "FROM accounting_journal_events WHERE epoch_id=%s",
            (epoch_id,),
        )
        movement = Decimal(cursor.fetchone()[0])
        cursor.execute(
            "UPDATE accounting_epochs SET baseline_wallet=%s,"
            "baseline_snapshot_id=%s,baseline_source_hash=%s WHERE id=%s",
            (Decimal(expected) - movement, snapshot_id, signed_hash, epoch_id),
        )
    cursor.execute("SET ROLE accounting_ingest")
    cursor.execute(
        "SELECT * FROM public.advance_accounting_ingestion_watermark("
        "%s,%s,'binance_fapi_v1_income',%s,%s,'reservation-test')",
        (pool_id, epoch_id, source_fresh_at, cutoff_at),
    )
    cursor.fetchone()
    cursor.execute(
        "SELECT * FROM public.record_futures_account_reconciliation_with_settlement("
        "%s,'USDT',%s,%s,%s,%s,%s,%s)",
        (
            epoch_id, asset, snapshot_id, Decimal(expected), source_fresh_at,
            source_fresh_at, entry_authorization,
        ),
    )
    result = cursor.fetchone()
    cursor.execute("RESET ROLE")
    assert result[1] == status
    return result[0]


def _entry_intent(
    cursor, pool_key: str, request_id: str, client_order_id: str,
    instrument_id: str, *, side: str = "BUY", position_side: str = "LONG",
    quantity: str = "1", notional: str = "100", leverage: str | None = "10",
    strategy_id: str = "S3", margin_mode: str = "ISOLATED",
    trader_id: str | None = None,
    authority_epoch_id=None,
):
    cursor.execute(
        "SELECT epoch_id,allocation_version,allocation_config_hash,"
        "capital_adjustment_version,capital_adjustment_hash,frozen_allocated_budget "
        "FROM public.read_strategy_capital_snapshot(%s,%s)",
        (pool_key, strategy_id),
    )
    authority_row = cursor.fetchone()
    assert authority_row is not None
    authority = list(authority_row)
    if authority_epoch_id is not None:
        authority[0] = authority_epoch_id
    cursor.execute(
        "SELECT public.record_strategy_entry_intent("
        "%s,%s,%s,%s,%s,%s,%s,%s,10,%s,%s,%s,%s,100,'test-price',"
        "TIMESTAMPTZ '2026-11-17 00:00:00+00',%s,'MARKET',%s,%s,%s,%s,%s,%s)",
        (
            pool_key, strategy_id, request_id, client_order_id, instrument_id, side,
            position_side, trader_id or strategy_id, Decimal(quantity), Decimal(notional),
            None if leverage is None else Decimal(leverage),
            None if leverage is None else margin_mode,
            "b" * 64,
            *authority,
        ),
    )


def _submitting_reservation(
    cursor, pool_key: str, request_id: str, client_order_id: str,
    instrument_id: str, *, strategy_id: str = "S3", trader_id: str | None = None,
    quantity: str = "1", notional: str = "10", leverage: str = "10",
):
    _entry_intent(
        cursor, pool_key, request_id, client_order_id, instrument_id,
        strategy_id=strategy_id, trader_id=trader_id, quantity=quantity,
        notional=notional, leverage=leverage,
    )
    cursor.execute(
        "SELECT public.reserve_strategy_capital("
        "%s,%s,%s,%s,'LONG','ENTRY_INCREASE','BUY',"
        "clock_timestamp()+interval '5 minutes')",
        (pool_key, strategy_id, request_id, instrument_id),
    )
    reservation = cursor.fetchone()[0]
    assert reservation["eligible"] is True
    cursor.execute(
        "SELECT public.mark_strategy_reservation_submitting(%s,%s)",
        (reservation["reservation_id"], client_order_id),
    )
    assert cursor.fetchone()[0]["state"] == "SUBMITTING"
    return reservation


def _record_reservation_lifecycle_event(cursor, reservation_id, payload):
    cursor.execute(
        "SELECT public.record_strategy_reservation_lifecycle_event(%s,%s::jsonb)",
        (reservation_id, json.dumps(payload, separators=(",", ":"))),
    )
    return cursor.fetchone()[0]


def _evaluate_reservation(
    cursor, pool_key: str, request_id: str, instrument_id: str, *,
    position_side: str = "LONG", order_class: str = "ENTRY_INCREASE",
    side: str = "BUY", strategy_id: str = "S3",
):
    cursor.execute(
        "SELECT public.evaluate_strategy_capital_reservation("
        "%s,%s,%s,%s,%s,%s,%s)",
        (
            pool_key, strategy_id, request_id, instrument_id,
            position_side, order_class, side,
        ),
    )
    return cursor.fetchone()[0]


def _validate_symbol_mutation(
    cursor, lease_id, generation: int, owner_instance_id: str,
    instrument_id: str, *, step_index: int = 1,
    plan_order: tuple[str, ...] = ("LEVERAGE",),
):
    values = {
        "MARGIN_TYPE": "ISOLATED",
        "LEVERAGE": "10.000000000000000000",
    }
    plan = {"steps": [{"kind": kind, "value": values[kind]} for kind in plan_order]}
    cursor.execute(
        "SELECT public.validate_symbol_risk_configuration_mutation("
        "%s,%s,'S3',%s,%s,%s::jsonb,%s)",
        (
            lease_id, generation, owner_instance_id, instrument_id,
            json.dumps(plan, separators=(",", ":")), step_index,
        ),
    )
    return cursor.fetchone()[0]


def _complete_symbol_risk(
    cursor, lease, owner_instance_id: str, instrument_id: str, *,
    leverage: str = "10", margin_mode: str = "ISOLATED", readback_at=None,
):
    readback_at = readback_at or datetime.now(timezone.utc)
    cursor.execute(
        "SELECT public.complete_symbol_risk_configuration("
        "%s,%s,'S3',%s,%s,%s,%s,%s)",
        (
            lease["lease_id"], lease["fencing_generation"], owner_instance_id,
            instrument_id, Decimal(leverage), margin_mode, readback_at,
        ),
    )
    return cursor.fetchone()[0]


def _insert_claim(
    cursor, pool_key: str, epoch_id, request_id: str, instrument_id: str,
    position_side: str, *, strategy_id: str = "S4",
    lifecycle_state: str = "ACTIVE", account_type: str = "futures",
):
    cursor.execute(
        "INSERT INTO strategy_instrument_claims("
        "strategy_id,instrument_id,account_type,venue,source,active,updated_at,note,"
        "request_id,pool_key,epoch_id,position_side,venue_position_id,"
        "lifecycle_state,created_at) VALUES("
        "%s,%s,%s,'BINANCE','test',true,clock_timestamp(),"
        "'claim conflict fixture',%s,%s,%s,%s,"
        "CASE WHEN %s='BOTH' THEN NULL ELSE %s||'-'||%s END,"
        "%s,clock_timestamp()) RETURNING claim_id",
        (
            strategy_id, instrument_id, account_type, request_id, pool_key,
            epoch_id, position_side, position_side, instrument_id,
            position_side, lifecycle_state,
        ),
    )
    return cursor.fetchone()[0]


def _persist_signed_reconciliation(
    connection, *, pool_id, epoch_id, observation, entry_authorization=False,
    expected_amount=Decimal("500"), observed_amount=Decimal("500"),
):
    writer = coordinator_repository.AccountingRepository(
        connection, revision="reservation-evidence-test",
    )
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE accounting_coordinator")
    snapshot_id = writer.persist_account_snapshot(
        str(pool_id), str(epoch_id), observation, freshness_state="FRESH",
    )
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT p.pool_kind,s.raw_payload_hash,s.fetched_at "
            "FROM accounting_pools p JOIN venue_account_snapshots s "
            "ON s.pool_id=p.id WHERE p.id=%s AND s.id=%s",
            (pool_id, snapshot_id),
        )
        pool_kind, snapshot_hash, snapshot_fresh_at = cursor.fetchone()
    if pool_kind == "SPOT":
        writer.record_spot_reconciliation(
            epoch_id=str(epoch_id), currency="USDT", asset="USDT",
            source_snapshot_id=snapshot_id,
            expected_amount=expected_amount, observed_amount=observed_amount,
            source_fresh_at=snapshot_fresh_at,
            evidence_watermark=snapshot_hash, status="HEALTHY",
            entry_authorization_enabled=entry_authorization,
            projection_verified=True,
        )
    else:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT cursor_event_time FROM accounting_ingestion_watermarks "
                "WHERE pool_id=%s AND epoch_id=%s "
                "AND source_endpoint='binance_fapi_v1_income'",
                (pool_id, epoch_id),
            )
            income_covered_through = cursor.fetchone()[0]
        writer.record_futures_reconciliation_with_settlement(
            epoch_id=str(epoch_id), currency="USDT", asset="USDT",
            source_snapshot_id=snapshot_id,
            projection_assertion=expected_amount,
            source_fresh_at=datetime.fromtimestamp(
                observation.fetched_at_ms / 1000, tz=timezone.utc,
            ),
            income_covered_through=income_covered_through,
            requested_authorization=entry_authorization,
            projection_verified=True,
        )
    result = writer.reconcile_capital_reservations(
        pool_id=str(pool_id), epoch_id=str(epoch_id),
    )
    with connection.cursor() as cursor:
        cursor.execute("RESET ROLE")
    return writer, result


def _futures_observation(
    identity, *, observed_at=None, open_orders=(), positions=(),
):
    observed_at = observed_at or datetime.now(timezone.utc)
    observed_at_ms = int(observed_at.timestamp() * 1000)
    return FuturesAccountObservation(
        source="binance_fapi_v2_account", asset="USDT",
        wallet_balance=Decimal("500"), total_margin_balance=Decimal("500"),
        total_unrealized_profit=Decimal("0"), available_balance=Decimal("500"),
        account_mode="single_asset", position_mode="hedge",
        single_asset_eligible=True, source_event_time_ms=observed_at_ms,
        fetched_at_ms=observed_at_ms, raw_payload_hash=f"signed-{identity}",
        open_orders=open_orders, positions=positions,
    )


def test_pool_epoch_lock_is_shared_by_adjustments_reservations_and_writers():
    compact = re.sub(r"\s+", " ", MIGRATION.read_text().lower())
    assert "lock_accounting_pool_epoch" in compact
    assert compact.count("perform public.lock_accounting_pool_epoch") >= 5
    for function in (
        "create_capital_adjustment_preview", "execute_capital_adjustment",
        "evaluate_strategy_capital_reservation", "reserve_strategy_capital",
        "append_accounting_journal_event", "append_strategy_attribution_event",
        "append_attributed_event_compensation_pair",
    ):
        assert function in compact
    assert "pg_advisory_xact_lock" in compact


def test_claim_fk_and_spot_inventory_lock_are_domain_safe():
    compact = re.sub(r"\s+", " ", MIGRATION.read_text().lower())
    assert "fk_strategy_instrument_claims_reservation" in compact
    assert "reservation_id" in compact
    assert "spot_sell" in compact
    assert "strategy_inventory_lots" in compact
    assert "unknown" in compact and "expired_blocked" in compact


def test_spot_sell_api_names_the_native_reservation_asset():
    compact = re.sub(r"\s+", " ", MIGRATION.read_text().lower())
    assert "reservation_asset" in compact
    assert "intent.desired_notional/intent.requested_leverage" in compact
    assert "intent.desired_quantity" in compact
    reserve = compact.split(
        "create or replace function public.reserve_strategy_capital", 1
    )[1].split("alter function public.reserve_strategy_capital", 1)[0]
    assert "p_risk_usdt" not in reserve


def test_live_direct_economic_insert_serializes_on_pool_epoch_lock(
    accounting_journal_pg,  # noqa: F811
):
    name, connection = accounting_journal_pg
    psycopg2 = pytest.importorskip("psycopg2")
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, f"lock-{uuid.uuid4().hex[:8]}")
    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )
    blocker = psycopg2.connect(dsn, connect_timeout=10)
    worker = psycopg2.connect(dsn, connect_timeout=10)
    blocker.autocommit = False
    worker.autocommit = True
    try:
        with blocker.cursor() as cursor:
            cursor.execute(
                "SELECT public.lock_accounting_pool_epoch(%s,%s)",
                (pool_id, epoch_id),
            )
        with worker.cursor() as cursor:
            cursor.execute("SET statement_timeout='500ms'")
            with pytest.raises(Exception, match="statement timeout"):
                cursor.execute(
                    "INSERT INTO venue_account_events("
                    "pool_id,epoch_id,source_endpoint,event_type,asset,venue_identity,"
                    "event_time,fetched_at,amount,raw_payload_hash,raw_payload) VALUES("
                    "%s,%s,'lock-test','DEPOSIT','USDT','blocked-direct',"
                    "clock_timestamp(),clock_timestamp(),1,'lock-hash','{}')",
                    (pool_id, epoch_id),
                )
        blocker.rollback()
        with worker.cursor() as cursor:
            cursor.execute("SET statement_timeout=0")
            cursor.execute(
                "INSERT INTO venue_account_events("
                "pool_id,epoch_id,source_endpoint,event_type,asset,venue_identity,"
                "event_time,fetched_at,amount,raw_payload_hash,raw_payload) VALUES("
                "%s,%s,'lock-test','DEPOSIT','USDT','released-direct',"
                "clock_timestamp(),clock_timestamp(),1,'lock-hash-2','{}')",
                (pool_id, epoch_id),
            )
    finally:
        blocker.close()
        worker.close()


def test_live_reservation_derives_risk_from_intent_and_rejects_unknown_leverage(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"derived-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "derived", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "derived-risk", "derived-client",
            "BTCUSDT-PERP.BINANCE", notional="1000", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','derived-risk','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        derived = cursor.fetchone()[0]
        assert derived["eligible"] is True
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT requested_quantity,risk_valuation_usdt FROM capital_reservations "
            "WHERE reservation_id=%s", (derived["reservation_id"],),
        )
        assert cursor.fetchone() == (Decimal("100"), Decimal("100"))
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT physical_headroom,max_deployable,block_reason "
            "FROM public.read_strategy_capital_snapshot(%s,'S3')", (pool_key,),
        )
        physical, deployable, reason = cursor.fetchone()
        assert physical == Decimal("400")
        assert deployable == Decimal("0")
        assert reason is None
        _entry_intent(
            cursor, pool_key, "unknown-risk", "unknown-client",
            "ETHUSDT-PERP.BINANCE", notional="1000", leverage=None,
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','unknown-risk','ETHUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        unknown = cursor.fetchone()[0]
        assert unknown["eligible"] is False
        assert "leverage and margin evidence" in unknown["block_reason"]
        cursor.execute("RESET ROLE")


def test_live_evaluate_and_reserve_share_identity_decision_and_explicit_units(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    cases = (
        {
            "kind": "FUTURES", "instrument": "BTCUSDT-PERP.BINANCE",
            "position_side": "LONG", "order_class": "ENTRY_INCREASE",
            "side": "BUY", "quantity": "2", "notional": "1000",
            "leverage": "10", "requirement": Decimal("100"),
        },
        {
            "kind": "SPOT", "instrument": "ETHUSDT.BINANCE",
            "position_side": "BOTH", "order_class": "ENTRY_INCREASE",
            "side": "BUY", "quantity": "0.25", "notional": "100",
            "leverage": None, "requirement": Decimal("100"),
        },
        {
            "kind": "SPOT", "instrument": "BTCUSDT.BINANCE",
            "position_side": "BOTH", "order_class": "SPOT_SELL",
            "side": "SELL", "quantity": "0.5", "notional": "50",
            "leverage": None, "requirement": Decimal("0.5"),
        },
    )
    with connection.cursor() as cursor:
        for index, case in enumerate(cases):
            pool_key = f"decision-parity-{index}-{uuid.uuid4().hex[:8]}"
            pool_id, epoch_id = _pool_epoch(cursor, pool_key, kind=case["kind"])
            _fixed_allocation(cursor, pool_id, epoch_id)
            fresh_at = datetime.now(timezone.utc).isoformat()
            snapshot_id = _snapshot(
                cursor, pool_id, epoch_id, f"decision-parity-{index}",
                wallet="500" if case["kind"] == "FUTURES" else None,
                spot_free=None if case["kind"] == "FUTURES" else "500",
                spot_locked=None if case["kind"] == "FUTURES" else "0",
                fetched_at=fresh_at,
            )
            _reconcile(
                cursor, epoch_id, snapshot_id, expected="500", observed="500",
                source_fresh_at=fresh_at,
            )
            if case["order_class"] == "SPOT_SELL":
                cursor.execute(
                    "INSERT INTO strategy_inventory_lots("
                    "pool_id,epoch_id,strategy_id,instrument_id,asset,base_quantity,"
                    "cost_amount,cost_currency,remaining_base_quantity,fee_amount,"
                    "client_order_id,venue_order_id,trade_id,lot_state,acquired_at) "
                    "VALUES(%s,%s,'S3',%s,'BTC',1,100,'USDT',1,0,"
                    "'decision-lot-client','decision-lot-venue',%s,'OPEN',"
                    "clock_timestamp())",
                    (pool_id, epoch_id, case["instrument"], f"decision-lot-{index}"),
                )
            request_id = f"decision-request-{index}"
            cursor.execute("SET ROLE strategy_user")
            _entry_intent(
                cursor, pool_key, request_id, f"decision-client-{index}",
                case["instrument"], side=case["side"],
                position_side=case["position_side"], quantity=case["quantity"],
                notional=case["notional"], leverage=case["leverage"],
            )
            evaluated = _evaluate_reservation(
                cursor, pool_key, request_id, case["instrument"],
                position_side=case["position_side"],
                order_class=case["order_class"], side=case["side"],
            )
            assert evaluated["eligible"] is True
            assert evaluated["native_side"] == case["side"]
            assert Decimal(evaluated["approved_order_quantity"]) == Decimal(
                case["quantity"]
            )
            assert Decimal(evaluated["approved_reservation_requirement"]) == case[
                "requirement"
            ]
            cursor.execute("RESET ROLE")
            cursor.execute(
                "SELECT count(*) FROM capital_reservations WHERE pool_id=%s",
                (pool_id,),
            )
            assert cursor.fetchone() == (0,)
            cursor.execute(
                "SELECT count(*) FROM strategy_instrument_claims WHERE epoch_id=%s",
                (epoch_id,),
            )
            assert cursor.fetchone() == (0,)
            cursor.execute(
                "SELECT count(*) FROM symbol_risk_configuration_leases "
                "WHERE epoch_id=%s", (epoch_id,),
            )
            assert cursor.fetchone() == (0,)
            cursor.execute("SET ROLE strategy_user")
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,%s,%s,%s,clock_timestamp()+interval '5 minutes')",
                (
                    pool_key, request_id, case["instrument"], case["position_side"],
                    case["order_class"], case["side"],
                ),
            )
            reserved = cursor.fetchone()[0]
            for key in (
                "eligible", "block_reason", "approved_order_quantity",
                "approved_reservation_requirement", "capital_policy_hash",
                "epoch_id", "native_side",
            ):
                assert reserved[key] == evaluated[key]
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,%s,%s,%s,clock_timestamp()+interval '5 minutes')",
                (
                    pool_key, request_id, case["instrument"], case["position_side"],
                    case["order_class"], case["side"].lower(),
                ),
            )
            replayed = cursor.fetchone()[0]
            assert replayed["replayed"] is True
            assert replayed["native_side"] == case["side"]
            assert replayed["approved_order_quantity"] == reserved[
                "approved_order_quantity"
            ]
            assert replayed["approved_reservation_requirement"] == reserved[
                "approved_reservation_requirement"
            ]
            cursor.execute("RESET ROLE")

        missing_pool = f"missing-decision-{uuid.uuid4().hex[:8]}"
        cursor.execute("SET ROLE strategy_user")
        missing_evaluated = _evaluate_reservation(
            cursor, missing_pool, "missing-request", "BTCUSDT-PERP.BINANCE",
            position_side="LONG", order_class="ENTRY_INCREASE", side="BUY",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','missing-request','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (missing_pool,),
        )
        missing_reserved = cursor.fetchone()[0]
        assert missing_reserved == missing_evaluated
        assert missing_reserved == {
            "eligible": False,
            "block_reason": "active epoch missing",
            "approved_order_quantity": None,
            "approved_reservation_requirement": None,
            "native_side": None,
            "capital_policy_hash": None,
            "epoch_id": None,
        }
        cursor.execute("RESET ROLE")


def test_live_reserve_denies_same_epoch_authority_change_without_residue(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"authority-toctou-{uuid.uuid4().hex[:8]}"
    request_id = f"authority-request-{uuid.uuid4().hex[:8]}"
    client_order_id = f"authority-client-{uuid.uuid4().hex[:8]}"
    instrument_id = "BTCUSDT-PERP.BINANCE"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor,
            pool_id,
            epoch_id,
            "authority-toctou",
            wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor,
            epoch_id,
            snapshot_id,
            expected="500",
            observed="500",
            source_fresh_at=fresh_at,
        )

        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor,
            pool_key,
            request_id,
            client_order_id,
            instrument_id,
            quantity="1",
            notional="100",
            leverage="10",
        )
        _entry_intent(
            cursor,
            pool_key,
            request_id,
            client_order_id,
            instrument_id,
            quantity="1",
            notional="100",
            leverage="10",
        )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*) FROM strategy_entry_authority_evidence evidence "
            "JOIN order_events intent ON intent.id=evidence.order_event_id "
            "WHERE intent.pool_id=%s AND intent.request_id=%s",
            (pool_id, request_id),
        )
        assert cursor.fetchone() == (1,)

        targets = [{"strategy_id": "S3", "target_realized_wallet": "110.000"}]
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.create_capital_adjustment_preview("
            "%s,'operator-a','same epoch authority change',%s::jsonb,%s,"
            "clock_timestamp()+interval '5 minutes')",
            (pool_id, json.dumps(targets), "d" * 64),
        )
        preview = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.execute_capital_adjustment("
            "%s,%s,'operator-a',%s,'same epoch authority change',%s::jsonb)",
            (pool_id, preview["preview_id"], "d" * 64, json.dumps(targets)),
        )
        assert cursor.fetchone()[0]["capital_version"] == 1
        cursor.execute("RESET ROLE")

        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, request_id, instrument_id),
        )
        denied = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")

        assert denied["eligible"] is False
        assert "sizing authority differs" in denied["block_reason"]
        cursor.execute(
            "SELECT count(*) FROM capital_reservations WHERE pool_id=%s",
            (pool_id,),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute(
            "SELECT count(*) FROM strategy_instrument_claims WHERE epoch_id=%s",
            (epoch_id,),
        )
        assert cursor.fetchone() == (0,)


def test_live_entry_intent_rejects_colliding_prior_epoch_authority_without_residue(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    source_pool_key = f"authority-prior-{uuid.uuid4().hex[:8]}"
    target_pool_key = f"authority-current-{uuid.uuid4().hex[:8]}"
    request_id = f"authority-epoch-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        source_pool_id, source_epoch_id = _pool_epoch(cursor, source_pool_key)
        _fixed_allocation(cursor, source_pool_id, source_epoch_id)
        target_pool_id, target_epoch_id = _pool_epoch(cursor, target_pool_key)
        _fixed_allocation(cursor, target_pool_id, target_epoch_id)

        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="sizing authority") as raised:
            _entry_intent(
                cursor,
                target_pool_key,
                request_id,
                f"authority-client-{uuid.uuid4().hex[:8]}",
                "BTCUSDT-PERP.BINANCE",
                authority_epoch_id=source_epoch_id,
            )
        assert getattr(raised.value, "pgcode", None) == "40001"
        cursor.execute("RESET ROLE")

        cursor.execute(
            "SELECT count(*) FROM order_events "
            "WHERE pool_id=%s AND epoch_id=%s AND request_id=%s",
            (target_pool_id, target_epoch_id, request_id),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute(
            "SELECT count(*) FROM strategy_entry_authority_evidence evidence "
            "JOIN order_events intent ON intent.id=evidence.order_event_id "
            "WHERE intent.pool_id=%s AND intent.epoch_id=%s",
            (target_pool_id, target_epoch_id),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute(
            "SELECT count(*) FROM capital_reservations WHERE pool_id=%s",
            (target_pool_id,),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute(
            "SELECT count(*) FROM strategy_instrument_claims WHERE epoch_id=%s",
            (target_epoch_id,),
        )
        assert cursor.fetchone() == (0,)


def test_live_entry_intent_rechecks_active_epoch_after_waiting_on_rollover_lock(
    accounting_journal_pg,  # noqa: F811
):
    psycopg2 = pytest.importorskip("psycopg2")
    name, connection = accounting_journal_pg
    pool_key = f"authority-rollover-{uuid.uuid4().hex[:8]}"
    request_id = f"authority-rollover-request-{uuid.uuid4().hex[:8]}"
    worker_application = f"authority-rollover-worker-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)

    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )
    blocker = psycopg2.connect(dsn, connect_timeout=10)
    worker = psycopg2.connect(
        dsn, connect_timeout=10, application_name=worker_application,
    )
    blocker.autocommit = False
    worker.autocommit = True
    try:
        with blocker.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended("
                "%s::text||E'\\x1f'||%s::text,0))",
                (pool_id, epoch_id),
            )

        def record_while_rollover_lock_is_held():
            with worker.cursor() as cursor:
                cursor.execute("SET ROLE strategy_user")
                try:
                    _entry_intent(
                        cursor,
                        pool_key,
                        request_id,
                        f"authority-rollover-client-{uuid.uuid4().hex[:8]}",
                        "BTCUSDT-PERP.BINANCE",
                    )
                except Exception as exc:  # exact SQLSTATE is asserted by the parent
                    return exc
                finally:
                    cursor.execute("RESET ROLE")
            return None

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(record_while_rollover_lock_is_held)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT wait_event_type FROM pg_stat_activity "
                        "WHERE application_name=%s",
                        (worker_application,),
                    )
                    row = cursor.fetchone()
                if row == ("Lock",):
                    break
                time.sleep(0.01)
            else:
                raise AssertionError("entry intent did not reach the pool/epoch lock")

            with blocker.cursor() as cursor:
                cursor.execute(
                    "UPDATE accounting_epochs SET state='CLOSED' WHERE id=%s",
                    (epoch_id,),
                )
            blocker.commit()
            failure = future.result(timeout=10)

        assert failure is not None
        assert getattr(failure, "pgcode", None) == "40001"
        assert "sizing authority" in str(failure)
    finally:
        blocker.rollback()
        blocker.close()
        worker.close()

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM order_events WHERE pool_id=%s AND request_id=%s",
            (pool_id, request_id),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute(
            "SELECT count(*) FROM strategy_entry_authority_evidence evidence "
            "JOIN order_events intent ON intent.id=evidence.order_event_id "
            "WHERE intent.pool_id=%s",
            (pool_id,),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute(
            "SELECT count(*) FROM capital_reservations WHERE pool_id=%s",
            (pool_id,),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute(
            "SELECT count(*) FROM strategy_instrument_claims WHERE epoch_id=%s",
            (epoch_id,),
        )
        assert cursor.fetchone() == (0,)


def test_live_evaluate_and_reserve_deny_claim_conflicts_but_allow_opposite_side(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"claim-decision-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "claim-decision", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        conflicts = (
            ("BTCUSDT-PERP.BINANCE", "LONG", "exact"),
            ("ETHUSDT-PERP.BINANCE", "BOTH", "wildcard"),
        )
        for instrument, existing_side, label in conflicts:
            _insert_claim(
                cursor, pool_key, epoch_id, f"existing-{label}", instrument,
                existing_side,
            )
            cursor.execute("SET ROLE strategy_user")
            request_id = f"claim-conflict-{label}"
            _entry_intent(
                cursor, pool_key, request_id, f"claim-client-{label}", instrument,
                position_side="LONG", notional="100", leverage="10",
            )
            cursor.execute("RESET ROLE")
            cursor.execute(
                "SELECT count(*) FROM capital_reservations WHERE pool_id=%s",
                (pool_id,),
            )
            reservation_count = cursor.fetchone()[0]
            cursor.execute(
                "SELECT count(*) FROM strategy_instrument_claims "
                "WHERE lower(pool_key)=lower(%s)", (pool_key,),
            )
            claim_count = cursor.fetchone()[0]
            cursor.execute("SET ROLE strategy_user")
            evaluated = _evaluate_reservation(
                cursor, pool_key, request_id, instrument,
                position_side="LONG",
            )
            assert evaluated["eligible"] is False
            assert evaluated["block_reason"] == (
                "strategy instrument claim conflicts with immutable entry intent"
            )
            assert evaluated["native_side"] == "BUY"
            cursor.execute("RESET ROLE")
            cursor.execute(
                "SELECT count(*) FROM capital_reservations WHERE pool_id=%s",
                (pool_id,),
            )
            assert cursor.fetchone() == (reservation_count,)
            cursor.execute(
                "SELECT count(*) FROM strategy_instrument_claims "
                "WHERE lower(pool_key)=lower(%s)", (pool_key,),
            )
            assert cursor.fetchone() == (claim_count,)
            cursor.execute("SET ROLE strategy_user")
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, request_id, instrument),
            )
            reserved = cursor.fetchone()[0]
            assert reserved == evaluated
            cursor.execute("RESET ROLE")
            cursor.execute(
                "SELECT count(*) FROM capital_reservations WHERE pool_id=%s",
                (pool_id,),
            )
            assert cursor.fetchone() == (reservation_count,)
            cursor.execute(
                "SELECT count(*) FROM strategy_instrument_claims "
                "WHERE lower(pool_key)=lower(%s)", (pool_key,),
            )
            assert cursor.fetchone() == (claim_count,)

        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "opposite-side", "opposite-side-client",
            "BTCUSDT-PERP.BINANCE", position_side="SHORT",
            notional="100", leverage="10",
        )
        opposite_evaluated = _evaluate_reservation(
            cursor, pool_key, "opposite-side", "BTCUSDT-PERP.BINANCE",
            position_side="SHORT",
        )
        assert opposite_evaluated["eligible"] is True
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','opposite-side','BTCUSDT-PERP.BINANCE','SHORT',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        opposite_reserved = cursor.fetchone()[0]
        assert opposite_reserved["eligible"] is True
        assert opposite_reserved["approved_order_quantity"] == (
            opposite_evaluated["approved_order_quantity"]
        )
        cursor.execute("RESET ROLE")


def test_live_entry_claim_authority_creates_reuses_and_denies_stale_or_other_owner(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"claim-reuse-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "claim-reuse", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        instrument = "BTCUSDT-PERP.BINANCE"
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "claim-create", "claim-create-client", instrument,
            position_side="LONG", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','claim-create',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument),
        )
        created = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT claim_id,lifecycle_state,reservation_id FROM "
            "strategy_instrument_claims WHERE reservation_id=%s",
            (created["reservation_id"],),
        )
        created_claim_id, created_state, linked_reservation = cursor.fetchone()
        assert created_state == "PROVISIONAL"
        assert str(linked_reservation) == created["reservation_id"]
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,'claim-create-client')",
            (created["reservation_id"],),
        )
        created_activation = cursor.fetchone()[0]
        assert str(created_activation["claim_id"]) == str(created_claim_id)
        assert created_activation["claim_state"] == "ACTIVE"

        _entry_intent(
            cursor, pool_key, "claim-reuse", "claim-reuse-client", instrument,
            position_side="LONG", notional="100", leverage="10",
        )
        reused_decision = _evaluate_reservation(
            cursor, pool_key, "claim-reuse", instrument, position_side="LONG",
        )
        assert reused_decision["eligible"] is True
        assert reused_decision["materialize_claim"] is False
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','claim-reuse',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument),
        )
        reused = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,'claim-reuse-client')",
            (reused["reservation_id"],),
        )
        reused_activation = cursor.fetchone()[0]
        assert str(reused_activation["claim_id"]) == str(created_claim_id)
        assert reused_activation["claim_state"] == "ACTIVE"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*),count(*) FILTER (WHERE reservation_id=%s) FROM "
            "strategy_instrument_claims WHERE lower(pool_key)=lower(%s) "
            "AND upper(instrument_id)=upper(%s)",
            (reused["reservation_id"], pool_key, instrument),
        )
        assert cursor.fetchone() == (1, 0)

        denied_claims = (
            ("SOLUSDT-PERP.BINANCE", "PROVISIONAL", "S3", "LONG"),
            ("ADAUSDT-PERP.BINANCE", "RELEASING", "S3", "LONG"),
            ("XRPUSDT-PERP.BINANCE", "RECOVERY_REQUIRED", "S3", "LONG"),
            ("DOGEUSDT-PERP.BINANCE", "ACTIVE", "S4", "LONG"),
            ("BNBUSDT-PERP.BINANCE", "ACTIVE", "S4", "BOTH"),
        )
        for index, (denied_instrument, state, owner, existing_side) in enumerate(
            denied_claims
        ):
            _insert_claim(
                cursor, pool_key, epoch_id, f"denied-existing-{index}",
                denied_instrument, existing_side, strategy_id=owner,
                lifecycle_state=state,
            )
            cursor.execute("SET ROLE strategy_user")
            _entry_intent(
                cursor, pool_key, f"denied-entry-{index}",
                f"denied-client-{index}", denied_instrument,
                position_side="LONG", notional="10", leverage="10",
            )
            denied = _evaluate_reservation(
                cursor, pool_key, f"denied-entry-{index}", denied_instrument,
                position_side="LONG",
            )
            assert denied["eligible"] is False
            assert denied["block_reason"] == (
                "strategy instrument claim conflicts with immutable entry intent"
            )
            cursor.execute("RESET ROLE")

        spot_pool_key = f"spot-claim-reuse-{uuid.uuid4().hex[:8]}"
        spot_pool_id, spot_epoch_id = _pool_epoch(cursor, spot_pool_key, kind="SPOT")
        _fixed_allocation(cursor, spot_pool_id, spot_epoch_id)
        spot_fresh_at = datetime.now(timezone.utc).isoformat()
        spot_snapshot_id = _snapshot(
            cursor, spot_pool_id, spot_epoch_id, "spot-claim-reuse",
            wallet=None, spot_free="500", spot_locked="0",
            fetched_at=spot_fresh_at,
        )
        _reconcile(
            cursor, spot_epoch_id, spot_snapshot_id, expected="500", observed="500",
            source_fresh_at=spot_fresh_at,
        )
        spot_instrument = "ETHUSDT.BINANCE"
        spot_claim_id = _insert_claim(
            cursor, spot_pool_key, spot_epoch_id, "spot-active-owner",
            spot_instrument, "BOTH", strategy_id="S3", account_type="spot",
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, spot_pool_key, "spot-buy-reuse", "spot-buy-reuse-client",
            spot_instrument, side="BUY", position_side="BOTH", quantity="0.1",
            notional="10", leverage=None,
        )
        spot_decision = _evaluate_reservation(
            cursor, spot_pool_key, "spot-buy-reuse", spot_instrument,
            position_side="BOTH", order_class="ENTRY_INCREASE", side="BUY",
        )
        assert spot_decision["eligible"] is True
        assert spot_decision["materialize_claim"] is False
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','spot-buy-reuse',%s,'BOTH','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (spot_pool_key, spot_instrument),
        )
        spot_reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting("
            "%s,'spot-buy-reuse-client')", (spot_reservation["reservation_id"],),
        )
        spot_activation = cursor.fetchone()[0]
        assert str(spot_activation["claim_id"]) == str(spot_claim_id)
        assert spot_activation["claim_state"] == "ACTIVE"
        cursor.execute("RESET ROLE")


def test_live_reused_reservation_persists_claim_and_recovers_only_reused_hold(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"claim-association-{uuid.uuid4().hex[:8]}"
        instrument = "BTCUSDT-PERP.BINANCE"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "claim-association", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "association-origin", "association-origin-client",
            instrument, position_side="LONG", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','association-origin',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument),
        )
        origin = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting("
            "%s,'association-origin-client')", (origin["reservation_id"],),
        )
        origin_activation = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        exposure_at = (datetime.now(timezone.utc) + timedelta(milliseconds=200)).isoformat()
        exposure_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "claim-association-exposure", wallet="500",
            fetched_at=exposure_at,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "BTCUSDT", "positionSide": "LONG",
                    "positionAmt": "1", "leverage": "10",
                    "marginType": "isolated",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, exposure_snapshot, expected="500", observed="500",
            source_fresh_at=exposure_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "association-reuse", "association-reuse-client",
            instrument, position_side="LONG", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','association-reuse',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument),
        )
        reused = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,%s,'S3','association-runner',"
            "clock_timestamp()+interval '4 minutes')",
            (reused["reservation_id"], pool_key, instrument),
        )
        reused_lease = cursor.fetchone()[0]
        first_step = _validate_symbol_mutation(
            cursor, reused_lease["lease_id"], 1, "association-runner", instrument,
            step_index=1, plan_order=("MARGIN_TYPE", "LEVERAGE"),
        )
        assert first_step["state"] == "MUTATING"
        cursor.execute("RESET ROLE")

        cursor.execute(
            "UPDATE symbol_risk_configuration_leases SET expires_at="
            "clock_timestamp()-interval '1 second' WHERE lease_id=%s",
            (reused_lease["lease_id"],),
        )
        cursor.execute("SET ROLE accounting_coordinator")
        cursor.execute(
            "SELECT public.expire_symbol_risk_configuration_leases(%s)",
            (pool_key,),
        )
        assert cursor.fetchone() == (1,)
        cursor.execute("RESET ROLE")
        signed_at = datetime.now(timezone.utc) + timedelta(milliseconds=500)
        signed_text = signed_at.isoformat()
        recovery_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "claim-association-lease-recovery",
            wallet="500", fetched_at=signed_text,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "BTCUSDT", "position_side": "LONG",
                    "quantity": "0", "leverage": "10",
                    "margin_mode": "ISOLATED",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, recovery_snapshot, expected="500", observed="500",
            source_fresh_at=signed_text,
        )
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.recover_symbol_risk_configuration("
            "%s,1,%s,'reused claim signed readback')",
            (reused_lease["lease_id"], signed_at),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute("RESET ROLE")

        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','association-reuse',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument),
        )
        restarted_replay = cursor.fetchone()[0]
        assert restarted_replay["replayed"] is True
        assert restarted_replay["reservation_id"] == reused["reservation_id"]
        assert str(restarted_replay["claim_id"]) == str(origin_activation["claim_id"])
        cursor.execute("RESET ROLE")

        cursor.execute(
            "SELECT reservation_id,claim_id,state FROM capital_reservations "
            "WHERE reservation_id IN(%s,%s) ORDER BY reservation_id",
            (origin["reservation_id"], reused["reservation_id"]),
        )
        rows = cursor.fetchall()
        assert len(rows) == 2
        assert {str(row[1]) for row in rows} == {
            str(origin_activation["claim_id"]),
        }
        with pytest.raises(Exception, match="claim association is immutable"):
            cursor.execute(
                "UPDATE capital_reservations SET claim_id=%s "
                "WHERE reservation_id=%s",
                (str(uuid.uuid4()), reused["reservation_id"]),
            )
        cursor.execute("BEGIN")
        cursor.execute(
            "UPDATE capital_reservations SET instrument_id='ETHUSDT-PERP.BINANCE' "
            "WHERE reservation_id=%s", (reused["reservation_id"],),
        )
        with pytest.raises(Exception, match="claim association domain is invalid"):
            cursor.execute(
                "SET CONSTRAINTS trg_validate_capital_reservation_claim_association "
                "IMMEDIATE"
            )
        cursor.execute("ROLLBACK")

        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT reservation_id,claim_id,claim_lifecycle_state,reservation_state "
            "FROM public.read_strategy_reservation_bootstrap(%s,'S3')",
            (pool_key,),
        )
        bootstrap = cursor.fetchall()
        assert len(bootstrap) == 2
        assert {str(row[0]) for row in bootstrap} == {
            str(origin["reservation_id"]), str(reused["reservation_id"]),
        }
        assert {str(row[1]) for row in bootstrap} == {
            str(origin_activation["claim_id"]),
        }
        cursor.execute("RESET ROLE")

        cursor.execute(
            "UPDATE capital_reservations SET expires_at=clock_timestamp()-interval '1 second' "
            "WHERE reservation_id=%s", (reused["reservation_id"],),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute("SELECT public.expire_strategy_reservations(%s)", (pool_key,))
        assert cursor.fetchone() == (1,)
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT lifecycle_state,active,reservation_id FROM strategy_instrument_claims "
            "WHERE claim_id=%s", (origin_activation["claim_id"],),
        )
        claim_state, claim_active, claim_origin = cursor.fetchone()
        assert (claim_state, claim_active, str(claim_origin)) == (
            "RECOVERY_REQUIRED", True, origin["reservation_id"],
        )

        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "association-third", "association-third-client",
            instrument, position_side="LONG", notional="10", leverage="10",
        )
        third = _evaluate_reservation(
            cursor, pool_key, "association-third", instrument,
            position_side="LONG",
        )
        assert third["eligible"] is False
        assert third["block_reason"] == (
            "strategy instrument claim conflicts with immutable entry intent"
        )
        cursor.execute("RESET ROLE")

        cursor.execute("SET ROLE accounting_manager")
        with pytest.raises(Exception, match="terminal venue order evidence is missing"):
            cursor.execute(
                "SELECT public.recover_orphaned_capital_reservation("
                "%s,%s,'manager-test','unknown')",
                (pool_id, reused["reservation_id"]),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "ts_event,ts_init,pool_id,epoch_id,position_side) VALUES("
            "'DENIED','TRADER','S3',%s,'association-reuse-client',"
            "1700000000000000100,1700000000000000101,%s,%s,'LONG')",
            (instrument, pool_id, epoch_id),
        )
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.recover_orphaned_capital_reservation("
            "%s,%s,'manager-test','proven no-submit')",
            (pool_id, reused["reservation_id"]),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT r.state,c.lifecycle_state,c.active,c.reservation_id "
            "FROM capital_reservations r JOIN strategy_instrument_claims c "
            "ON c.claim_id=r.claim_id WHERE r.reservation_id=%s",
            (origin["reservation_id"],),
        )
        origin_state, lifecycle, active, claim_origin = cursor.fetchone()
        assert (origin_state, lifecycle, active, str(claim_origin)) == (
            "SUBMITTING", "RECOVERY_REQUIRED", True, origin["reservation_id"],
        )


@pytest.mark.parametrize("recovery_order", (("origin", "reuse"), ("reuse", "origin")))
def test_live_claim_recovery_is_closed_over_every_linked_reservation(
    accounting_journal_pg, recovery_order,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"claim-recovery-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "claim-recovery", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )

        instrument = "BTCUSDT-PERP.BINANCE"
        cursor.execute("SET ROLE strategy_user")
        reservations = {}
        for label in ("origin", "reuse"):
            _entry_intent(
                cursor, pool_key, f"closed-{label}", f"closed-{label}-client",
                instrument, position_side="LONG", notional="10", leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, f"closed-{label}", instrument),
            )
            reservations[label] = cursor.fetchone()[0]
            cursor.execute(
                "SELECT public.mark_strategy_reservation_submitting(%s,%s)",
                (reservations[label]["reservation_id"], f"closed-{label}-client"),
            )
            cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE capital_reservations SET expires_at=clock_timestamp()-interval '1 second' "
            "WHERE reservation_id IN(%s,%s)",
            (
                reservations["origin"]["reservation_id"],
                reservations["reuse"]["reservation_id"],
            ),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute("SELECT public.expire_strategy_reservations(%s)", (pool_key,))
        assert cursor.fetchone() == (2,)
        cursor.execute("RESET ROLE")
        for index, label in enumerate(("origin", "reuse"), start=1):
            cursor.execute(
                "INSERT INTO order_events("
                "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "ts_event,ts_init,pool_id,epoch_id,position_side) VALUES("
                "'DENIED','TRADER','S3',%s,%s,%s,%s,%s,%s,'LONG')",
                (
                    instrument, f"closed-{label}-client",
                    1700000000000000200 + index * 2,
                    1700000000000000201 + index * 2,
                    pool_id, epoch_id,
                ),
            )
        recovery_at = datetime.now(timezone.utc).isoformat()
        recovery_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "claim-recovery-flat", wallet="500",
            fetched_at=recovery_at,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "BTCUSDT", "positionSide": "LONG",
                    "positionAmt": "0",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, recovery_snapshot, expected="500", observed="500",
            source_fresh_at=recovery_at,
        )

        first, second = recovery_order
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.recover_orphaned_capital_reservation("
            "%s,%s,'manager-test',%s)",
            (pool_id, reservations[first]["reservation_id"], f"recover {first}"),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT lifecycle_state,active FROM strategy_instrument_claims "
            "WHERE claim_id=%s", (reservations["origin"]["claim_id"],),
        )
        assert cursor.fetchone() == ("RECOVERY_REQUIRED", True)
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "closed-third", "closed-third-client", instrument,
            position_side="LONG", notional="1", leverage="10",
        )
        denied = _evaluate_reservation(
            cursor, pool_key, "closed-third", instrument, position_side="LONG",
        )
        assert denied["eligible"] is False
        assert denied["block_reason"] == (
            "strategy instrument claim conflicts with immutable entry intent"
        )
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.recover_orphaned_capital_reservation("
            "%s,%s,'manager-test',%s)",
            (pool_id, reservations[second]["reservation_id"], f"recover {second}"),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT lifecycle_state,active FROM strategy_instrument_claims "
            "WHERE claim_id=%s", (reservations["origin"]["claim_id"],),
        )
        assert cursor.fetchone() == ("RELEASED", False)
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT count(*) FROM public.read_strategy_reservation_bootstrap(%s,'S3')",
            (pool_key,),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute("RESET ROLE")

        surviving_instrument = "ETHUSDT-PERP.BINANCE"
        cursor.execute("SET ROLE strategy_user")
        surviving = {}
        for label in ("origin", "reuse"):
            _entry_intent(
                cursor, pool_key, f"surviving-{label}",
                f"surviving-{label}-client", surviving_instrument,
                position_side="LONG", notional="10", leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, f"surviving-{label}", surviving_instrument),
            )
            surviving[label] = cursor.fetchone()[0]
            cursor.execute(
                "SELECT public.mark_strategy_reservation_submitting(%s,%s)",
                (
                    surviving[label]["reservation_id"],
                    f"surviving-{label}-client",
                ),
            )
            cursor.fetchone()
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'surviving-reuse-client','surviving-reuse-venue')",
            (surviving["reuse"]["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id) VALUES("
            "'FILLED','TRADER','S3',%s,'surviving-reuse-client',"
            "'surviving-reuse-venue',1,1700000000000000290,"
            "1700000000000000291,%s,%s,'LONG','surviving-reuse-fill')",
            (surviving_instrument, pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'surviving-reuse-venue','surviving-reuse-fill',0.001,NULL)",
            (surviving["reuse"]["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "FILLED"
        cursor.execute("RESET ROLE")
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE capital_reservations SET expires_at=clock_timestamp()-interval '1 second' "
            "WHERE reservation_id=%s", (surviving["origin"]["reservation_id"],),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute("SELECT public.expire_strategy_reservations(%s)", (pool_key,))
        assert cursor.fetchone() == (1,)
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "ts_event,ts_init,pool_id,epoch_id,position_side) VALUES("
            "'DENIED','TRADER','S3',%s,'surviving-origin-client',"
            "1700000000000000300,1700000000000000301,%s,%s,'LONG')",
            (surviving_instrument, pool_id, epoch_id),
        )
        surviving_recovery_at = datetime.now(timezone.utc).isoformat()
        surviving_recovery_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "surviving-origin-flat", wallet="500",
            fetched_at=surviving_recovery_at,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "ETHUSDT", "positionSide": "LONG",
                    "positionAmt": "0",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, surviving_recovery_snapshot,
            expected="500", observed="500",
            source_fresh_at=surviving_recovery_at,
        )
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.recover_orphaned_capital_reservation("
            "%s,%s,'manager-test','origin no-submit')",
            (pool_id, surviving["origin"]["reservation_id"]),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT lifecycle_state,active,reservation_id FROM strategy_instrument_claims "
            "WHERE claim_id=%s", (surviving["origin"]["claim_id"],),
        )
        lifecycle, active, origin_id = cursor.fetchone()
        assert (lifecycle, active, str(origin_id)) == (
            "ACTIVE", True, surviving["origin"]["reservation_id"],
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT reservation_id,claim_lifecycle_state,reservation_state "
            "FROM public.read_strategy_reservation_bootstrap(%s,'S3')",
            (pool_key,),
        )
        assert cursor.fetchall() == [
            (surviving["reuse"]["reservation_id"], "ACTIVE", "FILLED")
        ]
        cursor.execute("RESET ROLE")

        pending_instrument = "SOLUSDT-PERP.BINANCE"
        cursor.execute("SET ROLE strategy_user")
        pending = {}
        for label in ("origin", "reuse"):
            _entry_intent(
                cursor, pool_key, f"pending-{label}", f"pending-{label}-client",
                pending_instrument, position_side="LONG", notional="10",
                leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, f"pending-{label}", pending_instrument),
            )
            pending[label] = cursor.fetchone()[0]
            cursor.execute(
                "SELECT public.mark_strategy_reservation_submitting(%s,%s)",
                (pending[label]["reservation_id"], f"pending-{label}-client"),
            )
            cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE capital_reservations SET expires_at=clock_timestamp()-interval '1 second' "
            "WHERE reservation_id=%s", (pending["origin"]["reservation_id"],),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute("SELECT public.expire_strategy_reservations(%s)", (pool_key,))
        assert cursor.fetchone() == (1,)
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "ts_event,ts_init,pool_id,epoch_id,position_side) VALUES("
            "'DENIED','TRADER','S3',%s,'pending-origin-client',"
            "1700000000000000310,1700000000000000311,%s,%s,'LONG')",
            (pending_instrument, pool_id, epoch_id),
        )
        pending_recovery_at = datetime.now(timezone.utc).isoformat()
        pending_recovery_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "pending-origin-flat", wallet="500",
            fetched_at=pending_recovery_at,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "SOLUSDT", "positionSide": "LONG",
                    "positionAmt": "0",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, pending_recovery_snapshot,
            expected="500", observed="500",
            source_fresh_at=pending_recovery_at,
        )
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.recover_orphaned_capital_reservation("
            "%s,%s,'manager-test','origin no-submit')",
            (pool_id, pending["origin"]["reservation_id"]),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT lifecycle_state,active FROM strategy_instrument_claims "
            "WHERE claim_id=%s", (pending["origin"]["claim_id"],),
        )
        assert cursor.fetchone() == ("RECOVERY_REQUIRED", True)


def test_orphan_recovery_requires_exact_fresh_signed_flat_proof(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    scenarios = (
        "missing_reconciliation",
        "stale_snapshot",
        "inactive_epoch",
        "ineligible_pool",
        "shadow_allocation",
        "unhealthy_reconciliation",
        "entry_authorization_disabled",
        "invalid_policy",
        "invalid_frozen_policy",
        "insufficient_house",
        "source_timestamp_mismatch",
        "futures_open_orders_missing",
        "futures_open_orders_null",
        "futures_open_orders_object",
        "futures_open_orders_string",
        "futures_open_orders_primitive_element",
        "futures_open_orders_missing_identity",
        "futures_open_orders_malformed_position_side",
        "futures_open_orders_mixed",
        "futures_positions_missing",
        "futures_positions_null",
        "futures_positions_object",
        "futures_positions_string",
        "futures_positions_primitive_element",
        "futures_positions_missing_field",
        "futures_positions_malformed_numeric",
        "futures_positions_mixed",
        "spot_open_orders_missing",
        "spot_open_orders_null",
        "spot_open_orders_object",
        "spot_open_orders_string",
        "spot_inventory_missing",
        "spot_inventory_null",
        "spot_inventory_object",
        "spot_inventory_string",
        "spot_inventory_primitive_element",
        "spot_inventory_missing_field",
        "spot_inventory_malformed_numeric",
        "spot_inventory_mixed",
        "spot_quote_inventory_missing",
        "spot_quote_inventory_null",
        "spot_quote_inventory_object",
        "spot_quote_inventory_string",
        "open_order",
        "nonflat_position",
        "spot_commitment",
        "exact_success",
    )
    with connection.cursor() as cursor:
        for index, scenario in enumerate(scenarios, start=1):
            is_spot = scenario == "spot_commitment" or scenario.startswith("spot_")
            requires_inventory = scenario.startswith("spot_inventory_")
            pool_key = f"orphan-proof-{scenario}-{uuid.uuid4().hex[:8]}"
            pool_id, epoch_id = _pool_epoch(
                cursor, pool_key, "SPOT" if is_spot else "FUTURES",
            )
            _fixed_allocation(
                cursor, pool_id, epoch_id,
                activation_state=(
                    "SHADOW" if scenario == "shadow_allocation" else "ACTIVE"
                ),
            )
            instrument = (
                "BTCUSDT.BINANCE" if is_spot else "BTCUSDT-PERP.BINANCE"
            )
            request_id = f"orphan-proof-{scenario}"
            client_order_id = f"orphan-proof-{scenario}-client"
            venue_order_id = f"orphan-proof-{scenario}-venue"
            claim_id = str(uuid.uuid4())
            cursor.execute("BEGIN")
            cursor.execute(
                "INSERT INTO capital_reservations("
                "claim_id,pool_id,epoch_id,pool_key,strategy_id,request_id,"
                "instrument_id,position_side,order_class,side,reservation_asset,"
                "requested_quantity,approved_quantity,held_quantity,"
                "committed_quantity,risk_valuation_usdt,risk_valuation_at,state,"
                "expires_at,client_order_id,venue_order_id,block_reason) VALUES("
                "%s,%s,%s,%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',%s,"
                "10,10,10,0,10,clock_timestamp(),'EXPIRED_BLOCKED',"
                "clock_timestamp()-interval '1 second',%s,%s,"
                "'unknown submission outcome requires venue recovery') "
                "RETURNING reservation_id",
                (
                    claim_id, pool_id, epoch_id, pool_key, request_id,
                    instrument, "BTC" if requires_inventory else "USDT",
                    client_order_id, venue_order_id,
                ),
            )
            reservation_id = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO strategy_instrument_claims("
                "claim_id,strategy_id,instrument_id,account_type,venue,source,"
                "active,updated_at,note,request_id,pool_key,epoch_id,"
                "position_side,venue_position_id,reservation_id,lifecycle_state,"
                "created_at) VALUES(%s,'S3',%s,%s,'BINANCE','test',true,"
                "clock_timestamp(),'orphan proof',%s,%s,%s,'LONG',%s,%s,"
                "'RECOVERY_REQUIRED',clock_timestamp())",
                (
                    claim_id, instrument, "spot" if is_spot else "futures",
                    request_id, pool_key, epoch_id,
                    f"{instrument}-LONG", reservation_id,
                ),
            )
            cursor.execute("COMMIT")
            cursor.execute(
                "INSERT INTO order_events("
                "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_order_id,ts_event,ts_init,pool_id,epoch_id,position_side) "
                "VALUES('DENIED','TRADER','S3',%s,%s,%s,%s,%s,%s,%s,'LONG')",
                (
                    instrument, client_order_id, venue_order_id,
                    1700000000001000000 + index * 2,
                    1700000000001000001 + index * 2,
                    pool_id, epoch_id,
                ),
            )
            if scenario != "missing_reconciliation":
                signed_at = datetime.now(timezone.utc)
                if scenario == "stale_snapshot":
                    signed_at -= timedelta(seconds=31)
                if is_spot:
                    raw_payload = {
                        "open_orders": [],
                        "inventory": [{"asset": "BTC", "locked": "0"}],
                    }
                    malformed_key = (
                        "open_orders" if scenario.startswith("spot_open_orders_")
                        else "inventory"
                        if requires_inventory
                        or scenario.startswith("spot_quote_inventory_")
                        else None
                    )
                    if malformed_key is not None and scenario.rsplit("_", 1)[1] in {
                        "missing", "null", "object", "string",
                    }:
                        malformed_kind = scenario.rsplit("_", 1)[1]
                        if malformed_kind == "missing":
                            raw_payload.pop(malformed_key)
                        elif malformed_kind == "null":
                            raw_payload[malformed_key] = None
                        elif malformed_kind == "object":
                            raw_payload[malformed_key] = {}
                        else:
                            raw_payload[malformed_key] = "malformed"
                    if scenario == "spot_inventory_primitive_element":
                        raw_payload["inventory"] = ["malformed"]
                    elif scenario == "spot_inventory_missing_field":
                        raw_payload["inventory"] = [{"asset": "BTC", "locked": "0"}]
                    elif scenario == "spot_inventory_malformed_numeric":
                        raw_payload["inventory"] = [{
                            "asset": "BTC", "free": "unknown", "locked": "0",
                        }]
                    elif scenario == "spot_inventory_mixed":
                        raw_payload["inventory"] = [
                            {"asset": "BTC", "free": "0", "locked": "0"},
                            {"asset": "ETH", "free": "1", "locked": "unknown"},
                        ]
                    snapshot_id = _snapshot(
                        cursor, pool_id, epoch_id, scenario,
                        wallet=None, spot_free="500",
                        spot_locked=(
                            "1" if scenario == "spot_commitment" else "0"
                        ),
                        fetched_at=signed_at.isoformat(), raw_payload=raw_payload,
                    )
                else:
                    raw_payload = {
                        "open_orders": ([{
                            "symbol": "BTCUSDT",
                            "clientOrderId": client_order_id,
                            "orderId": venue_order_id,
                            "positionSide": "LONG",
                        }] if scenario == "open_order" else []),
                        "positions": [{
                            "symbol": "BTCUSDT", "positionSide": "LONG",
                            "positionAmt": (
                                "1" if scenario == "nonflat_position" else "0"
                            ),
                        }],
                    }
                    malformed_key = (
                        "open_orders"
                        if scenario.startswith("futures_open_orders_")
                        else "positions"
                        if scenario.startswith("futures_positions_")
                        else None
                    )
                    if malformed_key is not None and scenario.rsplit("_", 1)[1] in {
                        "missing", "null", "object", "string",
                    }:
                        malformed_kind = scenario.rsplit("_", 1)[1]
                        if malformed_kind == "missing":
                            raw_payload.pop(malformed_key)
                        elif malformed_kind == "null":
                            raw_payload[malformed_key] = None
                        elif malformed_kind == "object":
                            raw_payload[malformed_key] = {}
                        else:
                            raw_payload[malformed_key] = "malformed"
                    if scenario == "futures_open_orders_primitive_element":
                        raw_payload["open_orders"] = ["malformed"]
                    elif scenario == "futures_open_orders_missing_identity":
                        raw_payload["open_orders"] = [{
                            "symbol": "BTCUSDT", "position_side": "LONG",
                        }]
                    elif scenario == "futures_open_orders_malformed_position_side":
                        raw_payload["open_orders"] = [{
                            "symbol": "BTCUSDT", "client_order_id": client_order_id,
                            "venue_order_id": venue_order_id,
                            "position_side": "SIDEWAYS",
                        }]
                    elif scenario == "futures_open_orders_mixed":
                        raw_payload["open_orders"] = [
                            {
                                "symbol": "BTCUSDT",
                                "client_order_id": client_order_id,
                                "venue_order_id": venue_order_id,
                                "position_side": "LONG",
                            },
                            {
                                "symbol": "ETHUSDT",
                                "client_order_id": "unrelated-client",
                                "position_side": "SHORT",
                            },
                        ]
                    elif scenario == "futures_positions_primitive_element":
                        raw_payload["positions"] = ["malformed"]
                    elif scenario == "futures_positions_missing_field":
                        raw_payload["positions"] = [{
                            "symbol": "BTCUSDT", "position_side": "LONG",
                        }]
                    elif scenario == "futures_positions_malformed_numeric":
                        raw_payload["positions"] = [{
                            "symbol": "BTCUSDT", "position_side": "LONG",
                            "quantity": "unknown",
                        }]
                    elif scenario == "futures_positions_mixed":
                        raw_payload["positions"] = [
                            {
                                "symbol": "BTCUSDT", "position_side": "LONG",
                                "quantity": "0",
                            },
                            {
                                "symbol": "ETHUSDT", "position_side": "SHORT",
                                "quantity": "unknown",
                            },
                        ]
                    snapshot_id = _snapshot(
                        cursor, pool_id, epoch_id, scenario, wallet="500",
                        freshness=(
                            "STALE"
                            if scenario == "unhealthy_reconciliation"
                            else "FRESH"
                        ),
                        fetched_at=signed_at.isoformat(), raw_payload=raw_payload,
                    )
                _reconcile(
                    cursor, epoch_id, snapshot_id,
                    expected=(
                        "501" if scenario == "spot_commitment" else "500"
                    ),
                    observed=(
                        "501" if scenario == "spot_commitment" else "500"
                    ),
                    source_fresh_at=signed_at.isoformat(),
                    status=(
                        "BROKEN" if scenario == "unhealthy_reconciliation"
                        else "HEALTHY"
                    ),
                    entry_authorization=(
                        scenario not in (
                            "unhealthy_reconciliation",
                            "entry_authorization_disabled",
                        )
                    ),
                )
                if scenario == "source_timestamp_mismatch":
                    cursor.execute(
                        "DROP TRIGGER trg_protect_account_reconciliation_run "
                        "ON account_reconciliation_runs",
                    )
                    cursor.execute(
                        "DROP TRIGGER trg_validate_account_reconciliation_run "
                        "ON account_reconciliation_runs",
                    )
                    cursor.execute(
                        "INSERT INTO account_reconciliation_runs("
                        "pool_id,epoch_id,operation_kind,status,currency,asset,"
                        "source_snapshot_id,expected_amount,observed_amount,difference,"
                        "source_fresh_at,evidence_watermark,entry_authorization_enabled) "
                        "SELECT %s,%s,'RECONCILIATION','HEALTHY','USDT','USDT',"
                        "%s,500,500,0,%s::timestamptz-interval '1 second',"
                        "raw_payload_hash,true FROM venue_account_snapshots WHERE id=%s",
                        (
                            pool_id, epoch_id, snapshot_id,
                            signed_at.isoformat(), snapshot_id,
                        ),
                    )
            if scenario == "inactive_epoch":
                cursor.execute(
                    "UPDATE accounting_epochs SET state='BLOCKED' WHERE id=%s",
                    (epoch_id,),
                )
            elif scenario == "ineligible_pool":
                cursor.execute(
                    "UPDATE accounting_pools SET eligibility_state='STALE' WHERE id=%s",
                    (pool_id,),
                )
            elif scenario == "invalid_policy":
                cursor.execute(
                    "UPDATE accounting_epochs SET tie_out_evidence="
                    "jsonb_set(tie_out_evidence,'{capital_risk_policy}',"
                    "'{\"house_reserve_floor\":\"0.000\"}'::jsonb) WHERE id=%s",
                    (epoch_id,),
                )
            elif scenario == "invalid_frozen_policy":
                cursor.execute(
                    "ALTER TABLE strategy_capital_allocations DROP CONSTRAINT "
                    "ck_strategy_allocation_capital_policy",
                )
                cursor.execute(
                    "DROP TRIGGER trg_validate_strategy_capital_allocation "
                    "ON strategy_capital_allocations",
                )
                cursor.execute(
                    "UPDATE strategy_capital_allocations SET capital_policy_hash='bad' "
                    "WHERE pool_id=%s AND epoch_id=%s AND strategy_id='S3'",
                    (pool_id, epoch_id),
                )
            elif scenario == "insufficient_house":
                _append(
                    cursor, epoch_id, None, "CAPITAL_TRANSFER", "0",
                    [
                        _posting(
                            "HOUSE", "HOUSE/RESERVE", "CAPITAL_TRANSFER", "-401",
                        ),
                        _posting(
                            "HOUSE", "HOUSE/UNATTRIBUTED", "CAPITAL_TRANSFER", "401",
                        ),
                    ],
                    key=f"orphan-house-floor-{uuid.uuid4()}",
                )
            cursor.execute(
                "SELECT public.read_capital_reservation_health(%s)",
                (pool_id,),
            )
            health = cursor.fetchone()[0]
            candidates = [
                reservation["orphan_recovery_candidate"]
                for strategy in health["strategies"]
                for reservation in strategy["reservations"]
                if str(reservation["reservation_id"]) == str(reservation_id)
            ]
            expected_candidates = (
                [] if scenario == "shadow_allocation"
                else [scenario == "exact_success"]
            )
            assert candidates == expected_candidates, scenario
            cursor.execute(
                "SELECT count(*) FROM nui_audit_log "
                "WHERE action='reservation_orphan_recovered' "
                "AND payload::jsonb->>'reservation_id'=%s",
                (str(reservation_id),),
            )
            before_audit = cursor.fetchone()[0]
            cursor.execute("SET ROLE accounting_manager")
            if scenario == "exact_success":
                cursor.execute(
                    "SELECT public.recover_orphaned_capital_reservation("
                    "%s,%s,'manager-test','exact signed proof')",
                    (pool_id, reservation_id),
                )
                assert cursor.fetchone()[0]["state"] == "RELEASED"
            else:
                with pytest.raises(
                    Exception,
                    match=(
                        "bounded capital reservation authority|"
                        "authoritative signed recovery proof"
                    ),
                ):
                    cursor.execute(
                        "SELECT public.recover_orphaned_capital_reservation("
                        "%s,%s,'manager-test','must reject contradiction')",
                        (pool_id, reservation_id),
                    )
            cursor.execute("RESET ROLE")
            cursor.execute(
                "SELECT state FROM capital_reservations WHERE reservation_id=%s",
                (reservation_id,),
            )
            expected_state = (
                "RELEASED" if scenario == "exact_success" else "EXPIRED_BLOCKED"
            )
            assert cursor.fetchone() == (expected_state,)
            cursor.execute(
                "SELECT count(*) FROM nui_audit_log "
                "WHERE action='reservation_orphan_recovered' "
                "AND payload::jsonb->>'reservation_id'=%s",
                (str(reservation_id),),
            )
            expected_audit = before_audit + (scenario == "exact_success")
            assert cursor.fetchone() == (expected_audit,)


def _recoverable_orphan_authority_case(cursor, label):
    pool_key = f"orphan-authority-{label}-{uuid.uuid4().hex[:8]}"
    pool_id, epoch_id = _pool_epoch(cursor, pool_key)
    _fixed_allocation(cursor, pool_id, epoch_id)
    instrument = "BTCUSDT-PERP.BINANCE"
    request_id = f"orphan-authority-{label}-{uuid.uuid4().hex[:8]}"
    client_order_id = f"{request_id}-client"
    venue_order_id = f"{request_id}-venue"
    claim_id = str(uuid.uuid4())
    cursor.execute("BEGIN")
    cursor.execute(
        "INSERT INTO capital_reservations("
        "claim_id,pool_id,epoch_id,pool_key,strategy_id,request_id,"
        "instrument_id,position_side,order_class,side,reservation_asset,"
        "requested_quantity,approved_quantity,held_quantity,"
        "committed_quantity,risk_valuation_usdt,risk_valuation_at,state,"
        "expires_at,client_order_id,venue_order_id,block_reason) VALUES("
        "%s,%s,%s,%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY','USDT',"
        "10,10,10,0,10,clock_timestamp(),'EXPIRED_BLOCKED',"
        "clock_timestamp()-interval '1 second',%s,%s,"
        "'unknown submission outcome requires venue recovery') "
        "RETURNING reservation_id",
        (
            claim_id, pool_id, epoch_id, pool_key, request_id,
            instrument, client_order_id, venue_order_id,
        ),
    )
    reservation_id = cursor.fetchone()[0]
    cursor.execute(
        "INSERT INTO strategy_instrument_claims("
        "claim_id,strategy_id,instrument_id,account_type,venue,source,active,"
        "updated_at,note,request_id,pool_key,epoch_id,position_side,"
        "venue_position_id,reservation_id,lifecycle_state,created_at) VALUES("
        "%s,'S3',%s,'futures','BINANCE','test',true,clock_timestamp(),"
        "'orphan authority concurrency',%s,%s,%s,'LONG',%s,%s,"
        "'RECOVERY_REQUIRED',clock_timestamp())",
        (
            claim_id, instrument, request_id, pool_key, epoch_id,
            f"{instrument}-LONG", reservation_id,
        ),
    )
    cursor.execute("COMMIT")
    cursor.execute(
        "INSERT INTO order_events("
        "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
        "venue_order_id,ts_event,ts_init,pool_id,epoch_id,position_side) "
        "VALUES('DENIED','TRADER','S3',%s,%s,%s,%s,%s,%s,%s,'LONG')",
        (
            instrument, client_order_id, venue_order_id,
            1700000000003000000, 1700000000003000001, pool_id, epoch_id,
        ),
    )
    signed_at = datetime.now(timezone.utc).isoformat()
    snapshot_id = _snapshot(
        cursor, pool_id, epoch_id, f"{label}-healthy", wallet="500",
        fetched_at=signed_at,
        raw_payload={
            "open_orders": [],
            "positions": [{
                "symbol": "BTCUSDT", "positionSide": "LONG",
                "positionAmt": "0",
            }],
        },
    )
    _reconcile(
        cursor, epoch_id, snapshot_id, expected="500", observed="500",
        source_fresh_at=signed_at,
    )
    writer_at = datetime.now(timezone.utc).isoformat()
    writer_snapshot_id = _snapshot(
        cursor, pool_id, epoch_id, f"{label}-writer", wallet="501",
        fetched_at=writer_at,
        raw_payload={
            "open_orders": [],
            "positions": [{
                "symbol": "BTCUSDT", "positionSide": "LONG",
                "positionAmt": "0",
            }],
        },
    )
    return {
        "pool_id": pool_id,
        "epoch_id": epoch_id,
        "reservation_id": reservation_id,
        "writer_snapshot_id": writer_snapshot_id,
        "writer_at": writer_at,
    }


def _write_orphan_recovery_authority(cursor, writer, case):
    if writer == "reconciliation":
        _reconcile(
            cursor, case["epoch_id"], case["writer_snapshot_id"],
            expected="500", observed="501", source_fresh_at=case["writer_at"],
            status="STALE", entry_authorization=False,
        )
    elif writer == "pool":
        cursor.execute(
            "UPDATE accounting_pools SET eligibility_state='STALE' WHERE id=%s",
            (case["pool_id"],),
        )
    else:
        cursor.execute(
            "UPDATE accounting_epochs SET state='BLOCKED' WHERE id=%s",
            (case["epoch_id"],),
        )


def _wait_for_application_lock(cursor, application_name):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        cursor.execute(
            "SELECT wait_event_type FROM pg_stat_activity "
            "WHERE application_name=%s",
            (application_name,),
        )
        row = cursor.fetchone()
        if row == ("Lock",):
            return
        time.sleep(0.01)
    raise AssertionError(f"{application_name} did not reach a lock wait")


@pytest.mark.parametrize("writer", ("reconciliation", "pool", "epoch"))
def test_orphan_recovery_serializes_authority_writers_in_both_orders(
    accounting_journal_pg, writer,  # noqa: F811
):
    psycopg2 = pytest.importorskip("psycopg2")
    name, connection = accounting_journal_pg
    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )

    with connection.cursor() as cursor:
        forward = _recoverable_orphan_authority_case(cursor, f"forward-{writer}")
    recovery = psycopg2.connect(dsn, connect_timeout=10)
    recovery.autocommit = False
    writer_application = f"orphan-writer-{writer}-{uuid.uuid4().hex[:8]}"
    try:
        with recovery.cursor() as cursor:
            cursor.execute("SET ROLE accounting_manager")
            cursor.execute(
                "SELECT public.recover_orphaned_capital_reservation("
                "%s,%s,'manager-test','serialized recovery')",
                (forward["pool_id"], forward["reservation_id"]),
            )
            assert cursor.fetchone()[0]["state"] == "RELEASED"

        def write_after_recovery():
            worker = psycopg2.connect(
                dsn, connect_timeout=10, application_name=writer_application,
            )
            worker.autocommit = True
            try:
                with worker.cursor() as cursor:
                    _write_orphan_recovery_authority(cursor, writer, forward)
                return True
            finally:
                worker.close()

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(write_after_recovery)
            with connection.cursor() as cursor:
                _wait_for_application_lock(cursor, writer_application)
            assert future.done() is False
            recovery.commit()
            assert future.result(timeout=10) is True
    finally:
        recovery.rollback()
        recovery.close()

    with connection.cursor() as cursor:
        reverse = _recoverable_orphan_authority_case(cursor, f"reverse-{writer}")
        cursor.execute(
            "SELECT count(*) FROM nui_audit_log "
            "WHERE action='reservation_orphan_recovered' "
            "AND payload::jsonb->>'reservation_id'=%s",
            (str(reverse["reservation_id"]),),
        )
        before_audit = cursor.fetchone()[0]
    authority_writer = psycopg2.connect(dsn, connect_timeout=10)
    authority_writer.autocommit = False
    recovery_application = f"orphan-recovery-{writer}-{uuid.uuid4().hex[:8]}"
    try:
        with authority_writer.cursor() as cursor:
            _write_orphan_recovery_authority(cursor, writer, reverse)

        def recover_after_writer():
            worker = psycopg2.connect(
                dsn, connect_timeout=10, application_name=recovery_application,
            )
            worker.autocommit = True
            try:
                with worker.cursor() as cursor:
                    cursor.execute("SET ROLE accounting_manager")
                    try:
                        cursor.execute(
                            "SELECT public.recover_orphaned_capital_reservation("
                            "%s,%s,'manager-test','must observe newer authority')",
                            (reverse["pool_id"], reverse["reservation_id"]),
                        )
                        return ("result", cursor.fetchone()[0])
                    except Exception as exc:
                        return ("error", str(exc))
            finally:
                worker.close()

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(recover_after_writer)
            with connection.cursor() as cursor:
                _wait_for_application_lock(cursor, recovery_application)
            assert future.done() is False
            authority_writer.commit()
            outcome, detail = future.result(timeout=10)
        assert outcome == "error"
        assert "bounded capital reservation authority is unavailable" in detail
    finally:
        authority_writer.rollback()
        authority_writer.close()

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT state FROM capital_reservations WHERE reservation_id=%s",
            (reverse["reservation_id"],),
        )
        assert cursor.fetchone() == ("EXPIRED_BLOCKED",)
        cursor.execute(
            "SELECT count(*) FROM nui_audit_log "
            "WHERE action='reservation_orphan_recovered' "
            "AND payload::jsonb->>'reservation_id'=%s",
            (str(reverse["reservation_id"]),),
        )
        assert cursor.fetchone() == (before_audit,)


def test_live_claim_release_rechecks_linked_reservations_and_pending_orders(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"claim-release-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "claim-release", wallet="500",
            fetched_at=fresh_at, raw_payload={"open_orders": [], "positions": []},
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        instrument = "SOLUSDT-PERP.BINANCE"
        cursor.execute("SET ROLE strategy_user")
        reservations = {}
        for label in ("origin", "reuse"):
            _entry_intent(
                cursor, pool_key, f"release-{label}", f"release-{label}-client",
                instrument, position_side="LONG", notional="10", leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, f"release-{label}", instrument),
            )
            reservations[label] = cursor.fetchone()[0]
            assert reservations[label]["eligible"] is True
            if label == "origin":
                cursor.execute(
                    "SELECT public.mark_strategy_reservation_submitting("
                    "%s,'release-origin-client')",
                    (reservations[label]["reservation_id"],),
                )
                cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE capital_reservations SET state='FILLED',held_quantity=0,"
            "committed_quantity=0 WHERE reservation_id=%s",
            (reservations["origin"]["reservation_id"],),
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="claim release is not proven safe"):
            cursor.execute(
                "SELECT public.begin_strategy_instrument_claim_release(%s)",
                (reservations["origin"]["reservation_id"],),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT public.release_strategy_reservation("
            "%s,clock_timestamp(),'reuse never submitted')",
            (reservations["reuse"]["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,quantity,ts_event,ts_init,pool_id,epoch_id,position_side) "
            "VALUES('UPDATED','TRADER','S3',%s,'release-origin-client',"
            "'release-origin-venue',1,1700000000000000400,1700000000000000401,"
            "%s,%s,'LONG')",
            (instrument, pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="claim release is not proven safe"):
            cursor.execute(
                "SELECT public.begin_strategy_instrument_claim_release(%s)",
                (reservations["origin"]["reservation_id"],),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,ts_event,ts_init,pool_id,epoch_id,position_side) "
            "VALUES('CANCELED','TRADER','S3',%s,'release-origin-client',"
            "'release-origin-venue',1700000000000000402,1700000000000000403,"
            "%s,%s,'LONG')",
            (instrument, pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.begin_strategy_instrument_claim_release(%s)",
            (reservations["origin"]["reservation_id"],),
        )
        assert cursor.fetchone()[0]["claim_state"] == "RELEASING"
        _entry_intent(
            cursor, pool_key, "release-third", "release-third-client", instrument,
            position_side="LONG", notional="1", leverage="10",
        )
        denied = _evaluate_reservation(
            cursor, pool_key, "release-third", instrument, position_side="LONG",
        )
        assert denied["eligible"] is False
        cursor.execute("RESET ROLE")

        injected_id = str(uuid.uuid4())
        cursor.execute(
            "INSERT INTO capital_reservations("
            "reservation_id,claim_id,pool_id,epoch_id,pool_key,strategy_id,request_id,"
            "instrument_id,position_side,order_class,side,reservation_asset,"
            "requested_quantity,approved_quantity,held_quantity,committed_quantity,"
            "risk_valuation_usdt,risk_valuation_at,state,expires_at) "
            "SELECT %s,claim_id,pool_id,epoch_id,pool_key,strategy_id,'release-injected',"
            "instrument_id,position_side,order_class,side,reservation_asset,1,1,1,0,1,"
            "risk_valuation_at,'HELD',clock_timestamp()+interval '5 minutes' "
            "FROM capital_reservations WHERE reservation_id=%s",
            (injected_id, reservations["origin"]["reservation_id"]),
        )
        with pytest.raises(Exception, match="claim finalization is stale"):
            cursor.execute(
                "SELECT public.finalize_strategy_instrument_claim_release("
                "%s,clock_timestamp(),'flat and terminal')",
                (reservations["origin"]["reservation_id"],),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT public.release_strategy_reservation("
            "%s,clock_timestamp(),'injected never submitted')",
            (injected_id,),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute(
            "SELECT public.finalize_strategy_instrument_claim_release("
            "%s,clock_timestamp(),'flat and terminal')",
            (reservations["origin"]["reservation_id"],),
        )
        assert cursor.fetchone()[0]["claim_state"] == "RELEASED"
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT count(*) FROM public.read_strategy_reservation_bootstrap(%s,'S3')",
            (pool_key,),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute("RESET ROLE")


def test_live_acquire_whitespace_alias_contends_on_canonical_decision_key(
    accounting_journal_pg,  # noqa: F811
):
    name, connection = accounting_journal_pg
    psycopg2 = pytest.importorskip("psycopg2")
    pool_key = f"lease-key-{uuid.uuid4().hex[:8]}"
    instrument = "LTCUSDT-PERP.BINANCE"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "lease-key", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        _insert_claim(
            cursor, pool_key, epoch_id, "lease-key-existing", instrument, "LONG",
            strategy_id="S3",
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "lease-key-entry", "lease-key-client", instrument,
            position_side="LONG", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','lease-key-entry',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )
    worker = psycopg2.connect(dsn, connect_timeout=10)
    worker.autocommit = False
    try:
        with worker.cursor() as worker_cursor:
            worker_cursor.execute("SET ROLE strategy_user")
            worker_cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3','alias-runner',"
                "clock_timestamp()+interval '4 minutes')",
                (
                    reservation["reservation_id"], f" {pool_key} ",
                    f" {instrument} ",
                ),
            )
            assert worker_cursor.fetchone()[0]["state"] == "HELD"
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_try_advisory_xact_lock(hashtextextended("
                    "lower(%s)||E'\\x1f'||upper(%s),0))",
                    (pool_key, instrument),
                )
                assert cursor.fetchone() == (False,)
                cursor.execute(
                    "SELECT pg_try_advisory_xact_lock(hashtextextended("
                    "lower(%s)||E'\\x1f'||upper(%s),0))",
                    (f" {pool_key} ", f" {instrument} "),
                )
                assert cursor.fetchone() == (True,)
    finally:
        worker.rollback()
        worker.close()
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM symbol_risk_configuration_leases WHERE pool_id=%s",
            (pool_id,),
        )
        assert cursor.fetchone() == (0,)


def test_live_symbol_lease_acquire_denies_distinct_claim_order_and_exposure(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"symbol-scope-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "symbol-scope-initial", wallet="500",
            fetched_at=fresh_at, raw_payload={"open_orders": [], "positions": []},
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )

        cursor.execute("SET ROLE strategy_user")
        reservations = {}
        for request_id, client_id, instrument, side in (
            ("same-long", "same-long-client", "BTCUSDT-PERP.BINANCE", "LONG"),
            ("same-short", "same-short-client", "BTCUSDT-PERP.BINANCE", "SHORT"),
            ("cross-target", "cross-target-client", "ETHUSDT-PERP.BINANCE", "LONG"),
            ("exposure-target", "exposure-client", "AVAXUSDT-PERP.BINANCE", "LONG"),
            ("order-target", "order-client", "LINKUSDT-PERP.BINANCE", "LONG"),
            ("db-order-target", "db-order-client", "DOTUSDT-PERP.BINANCE", "LONG"),
        ):
            _entry_intent(
                cursor, pool_key, request_id, client_id, instrument,
                position_side=side, notional="10", leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,%s,'ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, request_id, instrument, side),
            )
            reservation = cursor.fetchone()[0]
            assert reservation["eligible"] is True
            reservations[request_id] = reservation["reservation_id"]
        cursor.execute("RESET ROLE")
        _insert_claim(
            cursor, pool_key, epoch_id, "cross-owner",
            "ETHUSDT-PERP.BINANCE", "SHORT", strategy_id="S4",
        )
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,quantity,ts_event,ts_init,pool_id,epoch_id,position_side) "
            "VALUES('UPDATED','TRADER','S3','DOTUSDT-PERP.BINANCE',"
            "'db-order-client','db-order-venue',1,1700000000000000500,"
            "1700000000000000501,%s,%s,'LONG')",
            (pool_id, epoch_id),
        )

        signed_at = datetime.now(timezone.utc) + timedelta(milliseconds=200)
        signed_text = signed_at.isoformat()
        scoped = _snapshot(
            cursor, pool_id, epoch_id, "symbol-scope-conflicts", wallet="500",
            fetched_at=signed_text,
            raw_payload={
                "open_orders": [{
                    "symbol": "LINKUSDT", "clientOrderId": "foreign-open-order",
                    "positionSide": "LONG", "side": "BUY",
                    "origQty": "1", "executedQty": "0",
                }],
                "positions": [{
                    "symbol": "AVAXUSDT", "positionSide": "SHORT",
                    "positionAmt": "1", "leverage": "10",
                    "marginType": "isolated",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, scoped, expected="500", observed="500",
            source_fresh_at=signed_text,
        )
        cursor.execute("SET ROLE strategy_user")
        for request_id, instrument, padded in (
            ("same-long", "BTCUSDT-PERP.BINANCE", True),
            ("cross-target", "ETHUSDT-PERP.BINANCE", False),
            ("exposure-target", "AVAXUSDT-PERP.BINANCE", False),
            ("order-target", "LINKUSDT-PERP.BINANCE", False),
            ("db-order-target", "DOTUSDT-PERP.BINANCE", False),
        ):
            with pytest.raises(Exception, match="symbol-wide risk mutation is unsafe"):
                cursor.execute(
                    "SELECT public.authorize_symbol_risk_configuration("
                    "%s,%s,%s,'S3','symbol-scope-runner',"
                    "clock_timestamp()+interval '4 minutes')",
                    (
                        reservations[request_id],
                        f" {pool_key} " if padded else pool_key,
                        f" {instrument} " if padded else instrument,
                    ),
                )
        cursor.execute("RESET ROLE")


def test_live_symbol_lease_requires_current_exact_signed_exposure_and_replay(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"lease-signed-proof-{uuid.uuid4().hex[:8]}"
    instruments = (
        "SANDUSDT-PERP.BINANCE", "ATOMUSDT-PERP.BINANCE",
        "NEARUSDT-PERP.BINANCE", "APTUSDT-PERP.BINANCE",
        "ARBUSDT-PERP.BINANCE", "OPUSDT-PERP.BINANCE",
        "INJUSDT-PERP.BINANCE", "TIAUSDT-PERP.BINANCE",
        "SEIUSDT-PERP.BINANCE", "FILUSDT-PERP.BINANCE",
    )
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        initial_at = datetime.now(timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "lease-signed-proof-initial", wallet="500",
            fetched_at=initial_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=initial_at,
        )
        cursor.execute("SET ROLE strategy_user")
        reservations = {}
        for index, instrument in enumerate(instruments):
            request_id = f"signed-proof-{index}"
            _entry_intent(
                cursor, pool_key, request_id, f"signed-proof-client-{index}",
                instrument, position_side="LONG", notional="10", leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, request_id, instrument),
            )
            reservation = cursor.fetchone()[0]
            assert reservation["eligible"] is True
            reservations[instrument] = reservation["reservation_id"]
        cursor.execute("RESET ROLE")

        failure_cases = (
            ("missing-arrays", instruments[0], {}, None),
            (
                "malformed-array", instruments[1],
                {"open_orders": {}, "positions": []}, None,
            ),
            (
                "unknown-open-shape", instruments[2],
                {"open_orders": [{"clientOrderId": "unknown"}], "positions": []},
                None,
            ),
            (
                "unknown-quantity", instruments[3],
                {
                    "open_orders": [],
                    "positions": [{
                        "symbol": "APTUSDT", "positionSide": "LONG",
                        "positionAmt": "unknown",
                    }],
                },
                None,
            ),
            (
                "stale", instruments[4], {"open_orders": [], "positions": []},
                "stale",
            ),
            (
                "unhealthy", instruments[5], {"open_orders": [], "positions": []},
                "unhealthy",
            ),
            (
                "authorization-off", instruments[6],
                {"open_orders": [], "positions": []}, "authorization-off",
            ),
            (
                "watermark-mismatch", instruments[7],
                {"open_orders": [], "positions": []}, "watermark-mismatch",
            ),
        )
        for label, instrument, raw_payload, mutation in failure_cases:
            observed_at = datetime.now(timezone.utc).isoformat()
            snapshot_wallet = "499" if mutation == "unhealthy" else "500"
            snapshot_id = _snapshot(
                cursor, pool_id, epoch_id, f"lease-signed-{label}",
                wallet=snapshot_wallet,
                freshness="STALE" if mutation == "stale" else "FRESH",
                fetched_at=observed_at, raw_payload=raw_payload,
            )
            reconcile_options = {}
            if mutation == "stale":
                reconcile_options["status"] = "BROKEN"
                reconcile_options["entry_authorization"] = False
            elif mutation == "unhealthy":
                reconcile_options["status"] = "STALE"
                reconcile_options["entry_authorization"] = False
            elif mutation == "authorization-off":
                reconcile_options["entry_authorization"] = False
            run_id = _reconcile(
                cursor, epoch_id, snapshot_id, expected="500",
                observed=snapshot_wallet,
                source_fresh_at=observed_at, **reconcile_options,
            )
            if mutation == "watermark-mismatch":
                cursor.execute(
                    "DROP TRIGGER trg_protect_account_reconciliation_run "
                    "ON account_reconciliation_runs",
                )
                cursor.execute(
                    "DROP TRIGGER trg_validate_account_reconciliation_run "
                    "ON account_reconciliation_runs",
                )
                cursor.execute(
                    "UPDATE account_reconciliation_runs "
                    "SET evidence_watermark='mismatched-signed-payload' "
                    "WHERE id=%s",
                    (run_id,),
                )
            cursor.execute("SET ROLE strategy_user")
            with pytest.raises(
                Exception, match="signed symbol exposure evidence is unsafe",
            ):
                cursor.execute(
                    "SELECT public.authorize_symbol_risk_configuration("
                    "%s,%s,%s,'S3','signed-proof-runner',"
                    "clock_timestamp()+interval '4 minutes')",
                    (reservations[instrument], pool_key, instrument),
                )
            cursor.execute("RESET ROLE")
            cursor.execute(
                "SELECT count(*) FROM symbol_risk_configuration_leases "
                "WHERE instrument_id=%s", (instrument,),
            )
            assert cursor.fetchone() == (0,)

        valid_instrument = instruments[9]
        valid_at = datetime.now(timezone.utc).isoformat()
        valid_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-signed-valid", wallet="500",
            fetched_at=valid_at,
        )
        _reconcile(
            cursor, epoch_id, valid_snapshot, expected="500", observed="500",
            source_fresh_at=valid_at,
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,%s,'S3','signed-proof-runner',"
            "clock_timestamp()+interval '4 minutes')",
            (reservations[valid_instrument], pool_key, valid_instrument),
        )
        lease = cursor.fetchone()[0]
        assert lease["replayed"] is False
        cursor.execute("RESET ROLE")

        replay_bad_at = datetime.now(timezone.utc).isoformat()
        replay_bad = _snapshot(
            cursor, pool_id, epoch_id, "lease-signed-replay-bad", wallet="500",
            fetched_at=replay_bad_at, raw_payload={},
        )
        _reconcile(
            cursor, epoch_id, replay_bad, expected="500", observed="500",
            source_fresh_at=replay_bad_at,
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="signed symbol exposure evidence is unsafe"):
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3','signed-proof-runner',"
                "clock_timestamp()+interval '4 minutes')",
                (reservations[valid_instrument], pool_key, valid_instrument),
            )
        cursor.execute("RESET ROLE")
        replay_at = datetime.now(timezone.utc).isoformat()
        replay_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-signed-replay-valid", wallet="500",
            fetched_at=replay_at,
        )
        _reconcile(
            cursor, epoch_id, replay_snapshot, expected="500", observed="500",
            source_fresh_at=replay_at,
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,%s,'S3','signed-proof-runner',"
            "clock_timestamp()+interval '4 minutes')",
            (reservations[valid_instrument], pool_key, valid_instrument),
        )
        replayed = cursor.fetchone()[0]
        assert replayed["replayed"] is True
        assert replayed["lease_id"] == lease["lease_id"]
        cursor.execute("RESET ROLE")


def test_live_repository_signed_exposure_scientific_notation_is_target_scoped(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"lease-repository-proof-{uuid.uuid4().hex[:8]}"
    instrument = "BTCUSDT-PERP.BINANCE"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        initial_at = datetime.now(timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "lease-repository-initial", wallet="500",
            fetched_at=initial_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=initial_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "lease-repository-proof", "lease-repository-client",
            instrument, position_side="LONG", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','lease-repository-proof',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")

    observation = _futures_observation(
        "lease-repository-proof",
        open_orders=(
            SignedOpenOrderEvidence(
                symbol="ETHUSDT", client_order_id="unrelated-scientific",
                venue_order_id="unrelated-scientific-venue", side="BUY",
                position_side="LONG", status="NEW",
                original_quantity=Decimal("1E-18"),
                executed_quantity=Decimal("0E-18"),
            ),
            SignedOpenOrderEvidence(
                symbol="XRPUSDT", client_order_id="unrelated-close-position",
                venue_order_id="unrelated-close-position-venue", side="SELL",
                position_side="LONG", status="NEW", original_quantity=None,
                executed_quantity=None, close_position=True,
            ),
        ),
        positions=(
            SignedFuturesPositionEvidence(
                symbol="BTCUSDT", position_side="LONG", quantity=Decimal("0E-18"),
                leverage=Decimal("1E+1"), margin_mode="ISOLATED",
            ),
            SignedFuturesPositionEvidence(
                symbol="SOLUSDT", position_side="SHORT", quantity=Decimal("-1E-18"),
                leverage=Decimal("1E+1"), margin_mode="ISOLATED",
            ),
        ),
    )
    _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id,
        observation=observation, entry_authorization=True,
    )
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE strategy_user")
        for replayed in (False, True):
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3','repository-proof-runner',"
                "clock_timestamp()+interval '4 minutes')",
                (reservation["reservation_id"], pool_key, instrument),
            )
            lease = cursor.fetchone()[0]
            assert lease["replayed"] is replayed
        cursor.execute("RESET ROLE")


def test_live_signed_exposure_validation_is_strict_only_for_requested_symbol(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"lease-target-proof-{uuid.uuid4().hex[:8]}"
    instruments = (
        "ADAUSDT-PERP.BINANCE", "DOTUSDT-PERP.BINANCE",
        "LINKUSDT-PERP.BINANCE", "AVAXUSDT-PERP.BINANCE",
        "ATOMUSDT-PERP.BINANCE", "NEARUSDT-PERP.BINANCE",
        "FILUSDT-PERP.BINANCE", "APTUSDT-PERP.BINANCE",
        "ETCUSDT-PERP.BINANCE",
    )
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        initial_at = datetime.now(timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "lease-target-initial", wallet="500",
            fetched_at=initial_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=initial_at,
        )
        cursor.execute("SET ROLE strategy_user")
        reservations = {}
        for index, instrument in enumerate(instruments):
            request_id = f"lease-target-{index}"
            _entry_intent(
                cursor, pool_key, request_id, f"lease-target-client-{index}",
                instrument, position_side="LONG", notional="10", leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, request_id, instrument),
            )
            reservations[instrument] = cursor.fetchone()[0]["reservation_id"]
        cursor.execute("RESET ROLE")

        allowed_instrument = instruments[0]
        allowed_at = datetime.now(timezone.utc).isoformat()
        allowed_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-unrelated-malformed", wallet="500",
            fetched_at=allowed_at,
            raw_payload={
                "open_orders": [{
                    "symbol": "ETHUSDT", "close_position": True,
                    "original_quantity": "NaN", "executed_quantity": "Infinity",
                }],
                "positions": [
                    {"symbol": "ADAUSDT", "position_side": "LONG", "quantity": "0E-18"},
                    {"symbol": "XRPUSDT", "position_side": "UNKNOWN", "quantity": "NaN"},
                ],
            },
        )
        _reconcile(
            cursor, epoch_id, allowed_snapshot, expected="500", observed="500",
            source_fresh_at=allowed_at,
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,%s,'S3','target-proof-runner',"
            "clock_timestamp()+interval '4 minutes')",
            (reservations[allowed_instrument], pool_key, allowed_instrument),
        )
        assert cursor.fetchone()[0]["state"] == "HELD"
        cursor.execute("RESET ROLE")

        failure_cases = (
            (instruments[1], {"symbol": "DOTUSDT", "position_side": "LONG", "quantity": "NaN"}),
            (instruments[2], {"symbol": "LINKUSDT", "position_side": "LONG", "quantity": "Infinity"}),
            (instruments[3], {"symbol": "AVAXUSDT", "position_side": "LONG", "quantity": ""}),
            (instruments[4], {"symbol": "ATOMUSDT", "position_side": "LONG", "quantity": "1.2.3"}),
            (instruments[5], {"position_side": "LONG", "quantity": "0"}),
            (
                instruments[6],
                {
                    "instrument_id": "FILUSDT-PERP.BINANCE", "symbol": "SOLUSDT",
                    "position_side": "LONG", "quantity": "0",
                },
            ),
        )
        for index, (instrument, position) in enumerate(failure_cases):
            observed_at = datetime.now(timezone.utc).isoformat()
            snapshot_id = _snapshot(
                cursor, pool_id, epoch_id, f"lease-target-invalid-{index}", wallet="500",
                fetched_at=observed_at,
                raw_payload={"open_orders": [], "positions": [position]},
            )
            _reconcile(
                cursor, epoch_id, snapshot_id, expected="500", observed="500",
                source_fresh_at=observed_at,
            )
            cursor.execute("SET ROLE strategy_user")
            with pytest.raises(
                Exception, match="signed symbol exposure evidence is unsafe",
            ):
                cursor.execute(
                    "SELECT public.authorize_symbol_risk_configuration("
                    "%s,%s,%s,'S3','target-proof-runner',"
                    "clock_timestamp()+interval '4 minutes')",
                    (reservations[instrument], pool_key, instrument),
                )
            cursor.execute("RESET ROLE")
            cursor.execute(
                "SELECT count(*) FROM symbol_risk_configuration_leases "
                "WHERE instrument_id=%s", (instrument,),
            )
            assert cursor.fetchone() == (0,)

        order_instrument = instruments[7]
        order_at = datetime.now(timezone.utc).isoformat()
        order_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-target-scientific-order", wallet="500",
            fetched_at=order_at,
            raw_payload={
                "open_orders": [{
                    "symbol": "APTUSDT", "side": "BUY", "position_side": "LONG",
                    "close_position": False, "original_quantity": "1E-18",
                    "executed_quantity": "0E-18",
                }],
                "positions": [],
            },
        )
        _reconcile(
            cursor, epoch_id, order_snapshot, expected="500", observed="500",
            source_fresh_at=order_at,
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="symbol-wide risk mutation is unsafe"):
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3','target-proof-runner',"
                "clock_timestamp()+interval '4 minutes')",
                (reservations[order_instrument], pool_key, order_instrument),
            )
        cursor.execute("RESET ROLE")
        invalid_order_at = datetime.now(timezone.utc).isoformat()
        invalid_order_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-target-invalid-order", wallet="500",
            fetched_at=invalid_order_at,
            raw_payload={
                "open_orders": [{
                    "symbol": "APTUSDT", "side": "BUY", "position_side": "LONG",
                    "close_position": False, "original_quantity": "NaN",
                    "executed_quantity": "0",
                }],
                "positions": [],
            },
        )
        _reconcile(
            cursor, epoch_id, invalid_order_snapshot, expected="500", observed="500",
            source_fresh_at=invalid_order_at,
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(
            Exception, match="signed symbol exposure evidence is unsafe",
        ):
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3','target-proof-runner',"
                "clock_timestamp()+interval '4 minutes')",
                (reservations[order_instrument], pool_key, order_instrument),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*) FROM symbol_risk_configuration_leases "
            "WHERE instrument_id=%s", (order_instrument,),
        )
        assert cursor.fetchone() == (0,)

        close_instrument = instruments[8]
        close_at = datetime.now(timezone.utc).isoformat()
        close_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-target-close-position", wallet="500",
            fetched_at=close_at,
            raw_payload={
                "open_orders": [{
                    "symbol": "ETCUSDT", "side": "SELL", "position_side": "LONG",
                    "close_position": True,
                    "original_quantity": None, "executed_quantity": None,
                }],
                "positions": [],
            },
        )
        _reconcile(
            cursor, epoch_id, close_snapshot, expected="500", observed="500",
            source_fresh_at=close_at,
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="symbol-wide risk mutation is unsafe"):
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3','target-proof-runner',"
                "clock_timestamp()+interval '4 minutes')",
                (reservations[close_instrument], pool_key, close_instrument),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*) FROM symbol_risk_configuration_leases "
            "WHERE instrument_id=%s", (close_instrument,),
        )
        assert cursor.fetchone() == (0,)


def test_live_future_signed_exposure_is_rejected_before_authority_mutation(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"lease-future-proof-{uuid.uuid4().hex[:8]}"
    initial_instrument = "MATICUSDT-PERP.BINANCE"
    replay_instrument = "ALGOUSDT-PERP.BINANCE"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        initial_at = datetime.now(timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "lease-future-initial", wallet="500",
            fetched_at=initial_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=initial_at,
        )
        cursor.execute("SET ROLE strategy_user")
        reservations = {}
        for index, instrument in enumerate((initial_instrument, replay_instrument)):
            request_id = f"lease-future-{index}"
            _entry_intent(
                cursor, pool_key, request_id, f"lease-future-client-{index}",
                instrument, position_side="LONG", notional="10", leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, request_id, instrument),
            )
            reservations[instrument] = cursor.fetchone()[0]["reservation_id"]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,%s,'S3','future-proof-runner',"
            "clock_timestamp()+interval '4 minutes')",
            (reservations[replay_instrument], pool_key, replay_instrument),
        )
        replay_lease = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")

        future_at = (datetime.now(timezone.utc) + timedelta(seconds=2)).isoformat()
        future = _snapshot(
            cursor, pool_id, epoch_id, "lease-future-proof", wallet="500",
            fetched_at=future_at,
        )
        cursor.execute(
            "SELECT count(*),max(source_snapshot_id) "
            "FROM account_reconciliation_runs WHERE epoch_id=%s",
            (epoch_id,),
        )
        before_runs = cursor.fetchone()
        with pytest.raises(Exception, match="watermark coverage times are invalid"):
            _reconcile(
                cursor, epoch_id, future, expected="500", observed="500",
                source_fresh_at=future_at,
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*),max(source_snapshot_id) "
            "FROM account_reconciliation_runs WHERE epoch_id=%s",
            (epoch_id,),
        )
        assert cursor.fetchone() == before_runs
        cursor.execute(
            "SELECT count(*) FROM symbol_risk_configuration_leases "
            "WHERE instrument_id=%s", (initial_instrument,),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute(
            "SELECT state FROM symbol_risk_configuration_leases WHERE lease_id=%s",
            (replay_lease["lease_id"],),
        )
        assert cursor.fetchone() == ("HELD",)


def test_live_null_order_class_evaluate_reserve_parity_has_no_residue(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"null-order-class-{uuid.uuid4().hex[:8]}"
    instrument = "UNIUSDT-PERP.BINANCE"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "null-order-class", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "null-order-class", "null-order-class-client",
            instrument, position_side="LONG", notional="100", leverage="10",
        )
        evaluated = _evaluate_reservation(
            cursor, pool_key, "null-order-class", instrument,
            position_side="LONG", order_class=None, side="BUY",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','null-order-class',%s,'LONG',%s,'BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument, None),
        )
        reserved = cursor.fetchone()[0]
        assert reserved == evaluated
        assert reserved == {
            "eligible": False,
            "block_reason": "immutable ENTRY_INTENT identity is missing or contradictory",
            "approved_order_quantity": None,
            "approved_reservation_requirement": None,
            "native_side": None,
            "capital_policy_hash": None,
            "epoch_id": str(epoch_id),
        }
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT "
            "(SELECT count(*) FROM capital_reservations WHERE request_id='null-order-class'),"
            "(SELECT count(*) FROM strategy_instrument_claims "
            " WHERE request_id='null-order-class'),"
            "(SELECT count(*) FROM symbol_risk_configuration_leases "
            " WHERE instrument_id=%s)",
            (instrument,),
        )
        assert cursor.fetchone() == (0, 0, 0)


def test_live_lease_after_reservation_race_denies_opposite_side_request(
    accounting_journal_pg,  # noqa: F811
):
    name, connection = accounting_journal_pg
    psycopg2 = pytest.importorskip("psycopg2")
    pool_key = f"lease-reservation-race-{uuid.uuid4().hex[:8]}"
    instrument = "XRPUSDT-PERP.BINANCE"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "lease-reservation-race", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "lease-race-owner", "lease-race-owner-client",
            instrument, position_side="LONG", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','lease-race-owner',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument),
        )
        owner = cursor.fetchone()[0]
        _entry_intent(
            cursor, pool_key, "lease-race-other", "lease-race-other-client",
            instrument, position_side="SHORT", notional="10", leverage="10",
        )
        cursor.execute("RESET ROLE")

    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )
    lease_inserted = Event()
    allow_commit = Event()

    def acquire_then_commit():
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = False
        try:
            with worker.cursor() as cursor:
                cursor.execute("SET ROLE strategy_user")
                cursor.execute(
                    "SELECT public.authorize_symbol_risk_configuration("
                    "%s,%s,%s,'S3','lease-race-runner',"
                    "clock_timestamp()+interval '4 minutes')",
                    (owner["reservation_id"], pool_key, instrument),
                )
                lease = cursor.fetchone()[0]
                lease_inserted.set()
                assert allow_commit.wait(timeout=10)
            worker.commit()
            return lease
        finally:
            worker.close()

    def reserve_other_side():
        assert lease_inserted.wait(timeout=10)
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = True
        try:
            with worker.cursor() as cursor:
                cursor.execute("SET ROLE strategy_user")
                cursor.execute(
                    "SELECT public.reserve_strategy_capital("
                    "%s,'S3','lease-race-other',%s,'SHORT','ENTRY_INCREASE','BUY',"
                    "clock_timestamp()+interval '5 minutes')",
                    (pool_key, instrument),
                )
                return cursor.fetchone()[0]
        finally:
            worker.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        lease_future = executor.submit(acquire_then_commit)
        assert lease_inserted.wait(timeout=10)
        reserve_future = executor.submit(reserve_other_side)
        allow_commit.set()
        assert lease_future.result(timeout=10)["state"] == "HELD"
        denied = reserve_future.result(timeout=10)
    assert denied["eligible"] is False
    assert denied["block_reason"] == (
        "symbol risk configuration lease is held by another request"
    )
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM capital_reservations WHERE pool_id=%s "
            "AND request_id='lease-race-other'", (pool_id,),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute("SET ROLE strategy_user")
        evaluated = _evaluate_reservation(
            cursor, pool_key, "lease-race-other", instrument,
            position_side="SHORT",
        )
        assert evaluated == denied
        cursor.execute("RESET ROLE")


@pytest.mark.parametrize("failure_kind", ("expired", "lease_bound", "partial_hold"))
def test_live_wall_clock_expiry_fences_lease_authorization(
    accounting_journal_pg, failure_kind,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"pre-route-expiry-{failure_kind}-{uuid.uuid4().hex[:8]}"
    instrument = "BTCUSDT-PERP.BINANCE"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "pre-route-expiry", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )

        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, f"pre-route-{failure_kind}",
            f"pre-route-{failure_kind}-client", instrument,
            notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, f"pre-route-{failure_kind}", instrument),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        lease_expiry = "clock_timestamp()+interval '1 minute'"
        if failure_kind == "expired":
            cursor.execute(
                "UPDATE capital_reservations SET expires_at="
                "clock_timestamp()-interval '1 second' WHERE reservation_id=%s",
                (reservation["reservation_id"],),
            )
        elif failure_kind == "lease_bound":
            cursor.execute(
                "UPDATE capital_reservations SET expires_at="
                "clock_timestamp()+interval '1 minute' WHERE reservation_id=%s",
                (reservation["reservation_id"],),
            )
            lease_expiry = "clock_timestamp()+interval '2 minutes'"
        else:
            cursor.execute(
                "UPDATE capital_reservations SET held_quantity=approved_quantity/2 "
                "WHERE reservation_id=%s", (reservation["reservation_id"],),
            )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="exact held reservation and claim"):
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3','pre-route-runner'," + lease_expiry + ")",
                (reservation["reservation_id"], pool_key, instrument),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*) FROM symbol_risk_configuration_leases WHERE pool_id=%s",
            (pool_id,),
        )
        assert cursor.fetchone() == (0,)


@pytest.mark.parametrize("activation_kind", ("new", "replay"))
def test_live_wall_clock_expiry_fences_activation_before_evidence(
    accounting_journal_pg, activation_kind,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"activation-expiry-{activation_kind}-{uuid.uuid4().hex[:8]}"
    instrument = "XRPUSDT-PERP.BINANCE"
    client_id = f"activation-expiry-{activation_kind}-client"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, f"activation-expiry-{activation_kind}",
            wallet="500", fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, f"activation-expiry-{activation_kind}",
            client_id, instrument, notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, f"activation-expiry-{activation_kind}", instrument),
        )
        reservation = cursor.fetchone()[0]
        if activation_kind == "replay":
            cursor.execute(
                "SELECT public.mark_strategy_reservation_submitting(%s,%s)",
                (reservation["reservation_id"], client_id),
            )
            assert cursor.fetchone()[0]["state"] == "SUBMITTING"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE capital_reservations SET expires_at="
            "clock_timestamp()-interval '1 second' WHERE reservation_id=%s",
            (reservation["reservation_id"],),
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="claim activation or reservation hold is stale"):
            cursor.execute(
                "SELECT public.mark_strategy_reservation_submitting(%s,%s)",
                (reservation["reservation_id"], client_id),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT r.state,c.lifecycle_state FROM capital_reservations r "
            "JOIN strategy_instrument_claims c ON c.claim_id=r.claim_id "
            "WHERE r.reservation_id=%s", (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == (
            ("SUBMITTING", "ACTIVE") if activation_kind == "replay"
            else ("HELD", "PROVISIONAL")
        )


def test_live_expired_reservation_blocks_existing_lease_before_and_after_sweep(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"lease-reservation-expiry-{uuid.uuid4().hex[:8]}"
    instruments = ("LINKUSDT-PERP.BINANCE", "AVAXUSDT-PERP.BINANCE")
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "lease-reservation-expiry", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        reservations = {}
        leases = {}
        cursor.execute("SET ROLE strategy_user")
        for index, instrument in enumerate(instruments):
            request_id = f"lease-reservation-expiry-{index}"
            client_id = f"lease-reservation-client-{index}"
            _entry_intent(
                cursor, pool_key, request_id, client_id, instrument,
                notional="100", leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, request_id, instrument),
            )
            reservations[index] = cursor.fetchone()[0]
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3',%s,clock_timestamp()+interval '4 minutes')",
                (
                    reservations[index]["reservation_id"], pool_key, instrument,
                    f"lease-reservation-runner-{index}",
                ),
            )
            leases[index] = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE capital_reservations SET expires_at="
            "clock_timestamp()-interval '1 second' WHERE reservation_id IN(%s,%s)",
            (
                reservations[0]["reservation_id"],
                reservations[1]["reservation_id"],
            ),
        )

        cursor.execute("SET ROLE strategy_user")
        denied = _validate_symbol_mutation(
            cursor, leases[0]["lease_id"], 1, "lease-reservation-runner-0",
            instruments[0],
        )
        assert denied["authorized"] is False
        assert denied["state"] == "RECOVERY_REQUIRED"
        assert "reservation" in denied["block_reason"]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,lifecycle_state FROM capital_reservations r "
            "JOIN strategy_instrument_claims c ON c.claim_id=r.claim_id "
            "WHERE r.reservation_id=%s",
            (reservations[0]["reservation_id"],),
        )
        assert cursor.fetchone() == ("HELD", "PROVISIONAL")

        cursor.execute("SET ROLE strategy_user")
        cursor.execute("SELECT public.expire_strategy_reservations(%s)", (pool_key,))
        assert cursor.fetchone()[0] == 2
        with pytest.raises(Exception, match="exact held reservation and claim"):
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3','lease-reservation-runner-1',"
                "clock_timestamp()+interval '1 minute')",
                (reservations[1]["reservation_id"], pool_key, instruments[1]),
            )
        with pytest.raises(Exception, match="claim activation or reservation hold is stale"):
            cursor.execute(
                "SELECT public.mark_strategy_reservation_submitting(%s,%s)",
                (
                    reservations[1]["reservation_id"],
                    "lease-reservation-client-1",
                ),
            )
        swept_denied = _validate_symbol_mutation(
            cursor, leases[1]["lease_id"], 1, "lease-reservation-runner-1",
            instruments[1],
        )
        assert swept_denied["authorized"] is False
        assert swept_denied["state"] == "RECOVERY_REQUIRED"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT r.state,c.lifecycle_state,l.state "
            "FROM capital_reservations r "
            "JOIN strategy_instrument_claims c ON c.claim_id=r.claim_id "
            "JOIN symbol_risk_configuration_leases l ON l.lease_id=r.lease_id "
            "WHERE r.reservation_id=%s",
            (reservations[1]["reservation_id"],),
        )
        assert cursor.fetchone() == (
            "EXPIRED_BLOCKED", "RECOVERY_REQUIRED", "RECOVERY_REQUIRED",
        )


@pytest.mark.parametrize("operation", ("acquire", "activate", "validate"))
def test_live_expiry_sweep_serializes_against_pre_route_authorization(
    accounting_journal_pg, operation,  # noqa: F811
):
    name, connection = accounting_journal_pg
    psycopg2 = pytest.importorskip("psycopg2")
    pool_key = f"expiry-race-{operation}-{uuid.uuid4().hex[:8]}"
    instrument = "NEARUSDT-PERP.BINANCE"
    client_id = f"expiry-race-{operation}-client"
    runner = f"expiry-race-{operation}-runner"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, f"expiry-race-{operation}", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, f"expiry-race-{operation}", client_id, instrument,
            notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, f"expiry-race-{operation}", instrument),
        )
        reservation = cursor.fetchone()[0]
        lease = None
        if operation == "validate":
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3',%s,clock_timestamp()+interval '4 minutes')",
                (reservation["reservation_id"], pool_key, instrument, runner),
            )
            lease = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE capital_reservations SET expires_at="
            "clock_timestamp()-interval '1 second' WHERE reservation_id=%s",
            (reservation["reservation_id"],),
        )

    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )
    swept = Event()
    allow_commit = Event()
    attempted = Event()
    action_pid = {}

    def sweep_then_commit():
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = False
        try:
            with worker.cursor() as cursor:
                cursor.execute("SET ROLE strategy_user")
                cursor.execute(
                    "SELECT public.expire_strategy_reservations(%s)", (pool_key,),
                )
                affected = cursor.fetchone()[0]
                swept.set()
                assert allow_commit.wait(timeout=10)
            worker.commit()
            return affected
        finally:
            worker.close()

    def authorize_after_sweep():
        assert swept.wait(timeout=10)
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = True
        try:
            with worker.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                action_pid["value"] = cursor.fetchone()[0]
                cursor.execute("SET ROLE strategy_user")
                attempted.set()
                try:
                    if operation == "acquire":
                        cursor.execute(
                            "SELECT public.authorize_symbol_risk_configuration("
                            "%s,%s,%s,'S3',%s,clock_timestamp()+interval '1 minute')",
                            (reservation["reservation_id"], pool_key, instrument, runner),
                        )
                    elif operation == "activate":
                        cursor.execute(
                            "SELECT public.mark_strategy_reservation_submitting(%s,%s)",
                            (reservation["reservation_id"], client_id),
                        )
                    else:
                        cursor.execute(
                            "SELECT public.validate_symbol_risk_configuration_mutation("
                            "%s,1,'S3',%s,%s,%s::jsonb,1)",
                            (
                                lease["lease_id"], runner, instrument,
                                json.dumps({
                                    "steps": [{
                                        "kind": "LEVERAGE",
                                        "value": "10.000000000000000000",
                                    }],
                                }),
                            ),
                        )
                    return ("result", cursor.fetchone()[0])
                except Exception as exc:  # exact protected rejection asserted below
                    return ("error", str(exc))
        finally:
            worker.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        sweep_future = executor.submit(sweep_then_commit)
        assert swept.wait(timeout=10)
        action_future = executor.submit(authorize_after_sweep)
        assert attempted.wait(timeout=10)
        deadline = time.monotonic() + 5
        waiting = False
        while time.monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s",
                    (action_pid["value"],),
                )
                row = cursor.fetchone()
            if row and row[0] == "Lock":
                waiting = True
                break
            time.sleep(0.02)
        assert waiting is True
        assert action_future.done() is False
        allow_commit.set()
        assert sweep_future.result(timeout=10) == 1
        outcome, detail = action_future.result(timeout=10)

    if operation == "acquire":
        assert outcome == "error"
        assert "exact held reservation and claim" in detail
    elif operation == "activate":
        assert outcome == "error"
        assert "claim activation or reservation hold is stale" in detail
    else:
        assert outcome == "result"
        assert detail["authorized"] is False
        assert detail["state"] == "RECOVERY_REQUIRED"
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.state,c.lifecycle_state FROM capital_reservations r "
            "JOIN strategy_instrument_claims c ON c.claim_id=r.claim_id "
            "WHERE r.reservation_id=%s",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == ("EXPIRED_BLOCKED", "RECOVERY_REQUIRED")
        cursor.execute(
            "SELECT count(*) FROM symbol_risk_configuration_leases "
            "WHERE pool_id=%s AND state<>'RECOVERY_REQUIRED'", (pool_id,),
        )
        assert cursor.fetchone() == (0,)


@pytest.mark.parametrize("padded_aliases", (False, True))
def test_live_reservation_first_race_denies_waiting_lease_without_materializing(
    accounting_journal_pg, padded_aliases,  # noqa: F811
):
    name, connection = accounting_journal_pg
    psycopg2 = pytest.importorskip("psycopg2")
    pool_key = f"reservation-first-race-{uuid.uuid4().hex[:8]}"
    instrument = "UNIUSDT-PERP.BINANCE"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "reservation-first-race", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "reservation-first-owner", "reservation-first-owner-client",
            instrument, position_side="LONG", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','reservation-first-owner',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument),
        )
        owner = cursor.fetchone()[0]
        _entry_intent(
            cursor, pool_key, "reservation-first-blocker",
            "reservation-first-blocker-client", instrument,
            position_side="SHORT", notional="10", leverage="10",
        )
        cursor.execute("RESET ROLE")

    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )
    reservation_inserted = Event()
    allow_reservation_commit = Event()
    acquire_attempted = Event()
    acquire_pid = {}

    def reserve_then_commit():
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = False
        try:
            with worker.cursor() as cursor:
                cursor.execute("SET ROLE strategy_user")
                cursor.execute(
                    "SELECT public.reserve_strategy_capital("
                    "%s,'S3','reservation-first-blocker',%s,'SHORT',"
                    "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
                    (
                        f" {pool_key} " if padded_aliases else pool_key,
                        f" {instrument} " if padded_aliases else instrument,
                    ),
                )
                blocker = cursor.fetchone()[0]
                assert blocker["eligible"] is True
                reservation_inserted.set()
                assert allow_reservation_commit.wait(timeout=10)
            worker.commit()
            return blocker
        finally:
            worker.close()

    def acquire_waiting_lease():
        assert reservation_inserted.wait(timeout=10)
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = False
        try:
            with worker.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                acquire_pid["value"] = cursor.fetchone()[0]
                cursor.execute("SET ROLE strategy_user")
                acquire_attempted.set()
                try:
                    cursor.execute(
                        "SELECT public.authorize_symbol_risk_configuration("
                        "%s,%s,%s,'S3','reservation-first-runner',"
                        "clock_timestamp()+interval '4 minutes')",
                        (
                            owner["reservation_id"],
                            f" {pool_key} " if padded_aliases else pool_key,
                            f" {instrument} " if padded_aliases else instrument,
                        ),
                    )
                    return ("allowed", cursor.fetchone()[0])
                except Exception as exc:  # exact server rejection asserted below
                    worker.rollback()
                    return ("denied", str(exc))
        finally:
            worker.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        reservation_future = executor.submit(reserve_then_commit)
        assert reservation_inserted.wait(timeout=10)
        acquire_future = executor.submit(acquire_waiting_lease)
        assert acquire_attempted.wait(timeout=10)
        deadline = time.monotonic() + 5
        waiting = False
        while time.monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s",
                    (acquire_pid["value"],),
                )
                row = cursor.fetchone()
            if row and row[0] == "Lock":
                waiting = True
                break
            time.sleep(0.02)
        assert waiting is True
        assert acquire_future.done() is False
        allow_reservation_commit.set()
        blocker = reservation_future.result(timeout=10)
        outcome, detail = acquire_future.result(timeout=10)
    assert blocker["state"] == "HELD"
    assert outcome == "denied"
    assert "symbol-wide risk mutation is unsafe" in detail
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM symbol_risk_configuration_leases "
            "WHERE pool_id=%s AND instrument_id=%s",
            (pool_id, instrument),
        )
        assert cursor.fetchone() == (0,)


def test_live_concurrent_reservations_materialize_only_one_claim_decision(
    accounting_journal_pg,  # noqa: F811
):
    name, connection = accounting_journal_pg
    psycopg2 = pytest.importorskip("psycopg2")
    pool_key = f"claim-race-{uuid.uuid4().hex[:8]}"
    instrument = "SOLUSDT-PERP.BINANCE"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "claim-race", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        for index in (1, 2):
            _entry_intent(
                cursor, pool_key, f"race-{index}", f"race-client-{index}",
                instrument, position_side="LONG", notional="100", leverage="10",
            )
        cursor.execute("RESET ROLE")
    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )

    def reserve(request_index: int):
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = True
        try:
            with worker.cursor() as cursor:
                cursor.execute("SET ROLE strategy_user")
                cursor.execute(
                    "SELECT public.reserve_strategy_capital("
                    "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                    "clock_timestamp()+interval '5 minutes')",
                    (pool_key, f"race-{request_index}", instrument),
                )
                return cursor.fetchone()[0]
        finally:
            worker.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(reserve, (1, 2)))
    assert sorted(result["eligible"] for result in results) == [False, True]
    denied = next(result for result in results if not result["eligible"])
    assert denied["block_reason"] == (
        "strategy instrument claim conflicts with immutable entry intent"
    )
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM capital_reservations WHERE pool_id=%s",
            (pool_id,),
        )
        assert cursor.fetchone() == (1,)
        cursor.execute(
            "SELECT count(*) FROM strategy_instrument_claims "
            "WHERE lower(pool_key)=lower(%s) AND upper(instrument_id)=upper(%s) "
            "AND active AND lifecycle_state<>'RELEASED'",
            (pool_key, instrument),
        )
        assert cursor.fetchone() == (1,)


def test_live_evaluate_and_reserve_share_headroom_and_lease_denials(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"negative-parity-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "negative-parity", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "headroom-held", "headroom-held-client",
            "BTCUSDT-PERP.BINANCE", notional="800", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','headroom-held','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        assert cursor.fetchone()[0]["eligible"] is True
        _entry_intent(
            cursor, pool_key, "headroom-denied", "headroom-denied-client",
            "ETHUSDT-PERP.BINANCE", notional="300", leverage="10",
        )
        evaluated_headroom = _evaluate_reservation(
            cursor, pool_key, "headroom-denied", "ETHUSDT-PERP.BINANCE",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','headroom-denied','ETHUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reserved_headroom = cursor.fetchone()[0]
        assert evaluated_headroom == reserved_headroom
        assert evaluated_headroom["eligible"] is False
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO symbol_risk_configuration_leases("
            "pool_id,epoch_id,pool_key,instrument_id,owner_strategy_id,"
            "owner_instance_id,state,fencing_generation,expires_at) VALUES("
            "%s,%s,%s,'ADAUSDT-PERP.BINANCE','S3','same-strategy-other-request',"
            "'HELD',1,"
            "clock_timestamp()+interval '5 minutes')",
            (pool_id, epoch_id, pool_key),
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "lease-denied", "lease-denied-client",
            "ADAUSDT-PERP.BINANCE", position_side="SHORT",
            notional="10", leverage="10",
        )
        evaluated_lease = _evaluate_reservation(
            cursor, pool_key, "lease-denied", "ADAUSDT-PERP.BINANCE",
            position_side="SHORT",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','lease-denied','ADAUSDT-PERP.BINANCE','SHORT',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reserved_lease = cursor.fetchone()[0]
        assert evaluated_lease == reserved_lease
        assert evaluated_lease["eligible"] is False
        assert evaluated_lease["block_reason"] == (
            "symbol risk configuration lease is held by another request"
        )
        cursor.execute("RESET ROLE")


def test_live_symbol_mutation_validator_binds_plan_order_identity_and_values(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"mutation-plan-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "mutation-plan", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "mutation-request", "mutation-client",
            "BTCUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','mutation-request','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reservation = cursor.fetchone()[0]
        for invalid_instance in (None, "", " runner-plan", "runner-plan "):
            with pytest.raises(Exception, match="exact held reservation and claim"):
                cursor.execute(
                    "SELECT public.authorize_symbol_risk_configuration("
                    "%s,%s,'BTCUSDT-PERP.BINANCE','S3',%s,"
                    "clock_timestamp()+interval '4 minutes')",
                    (reservation["reservation_id"], pool_key, invalid_instance),
                )
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'BTCUSDT-PERP.BINANCE','S3','runner-plan',"
            "clock_timestamp()+interval '4 minutes')",
            (reservation["reservation_id"], pool_key),
        )
        lease = cursor.fetchone()[0]
        plan = (
            '{"steps":[{"kind":"MARGIN_TYPE","value":"ISOLATED"},'
            '{"kind":"LEVERAGE","value":"10.000000000000000000"}]}'
        )
        wrong_value = (
            '{"steps":[{"kind":"MARGIN_TYPE","value":"ISOLATED"},'
            '{"kind":"LEVERAGE","value":"5.000000000000000000"}]}'
        )
        cursor.execute(
            "SELECT public.validate_symbol_risk_configuration_mutation("
            "%s,1,'S3',' runner-plan ','BTCUSDT-PERP.BINANCE',%s::jsonb,1)",
            (lease["lease_id"], plan),
        )
        assert cursor.fetchone()[0]["authorized"] is False
        with pytest.raises(Exception, match="does not exist|permission denied"):
            cursor.execute(
                "SELECT public.commit_symbol_risk_configuration(%s,1,'LEVERAGE')",
                (lease["lease_id"],),
            )
        cursor.execute(
            "SELECT public.validate_symbol_risk_configuration_mutation("
            "%s,1,'S3','runner-plan','BTCUSDT-PERP.BINANCE',%s::jsonb,1)",
            (lease["lease_id"], wrong_value),
        )
        assert cursor.fetchone()[0]["authorized"] is False
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,mutation_plan,last_validated_step FROM "
            "symbol_risk_configuration_leases WHERE lease_id=%s",
            (lease["lease_id"],),
        )
        assert cursor.fetchone() == ("HELD", None, 0)
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.validate_symbol_risk_configuration_mutation("
            "%s,1,'S3','runner-plan','BTCUSDT-PERP.BINANCE',%s::jsonb,2)",
            (lease["lease_id"], plan),
        )
        assert cursor.fetchone()[0]["authorized"] is False
        cursor.execute(
            "SELECT public.validate_symbol_risk_configuration_mutation("
            "%s,1,'S3','runner-plan','BTCUSDT-PERP.BINANCE',%s::jsonb,1)",
            (lease["lease_id"], plan),
        )
        first = cursor.fetchone()[0]
        assert first["authorized"] is True
        assert first["state"] == "MUTATING"
        assert first["last_validated_step"] == 1
        cursor.execute(
            "SELECT public.validate_symbol_risk_configuration_mutation("
            "%s,1,'S3','runner-plan','BTCUSDT-PERP.BINANCE',%s::jsonb,1)",
            (lease["lease_id"], plan),
        )
        assert cursor.fetchone()[0]["replayed"] is True
        cursor.execute(
            "SELECT public.validate_symbol_risk_configuration_mutation("
            "%s,1,'S3','runner-plan','BTCUSDT-PERP.BINANCE',%s::jsonb,2)",
            (lease["lease_id"], plan),
        )
        second = cursor.fetchone()[0]
        assert second["authorized"] is True
        assert second["last_validated_step"] == 2
        cursor.execute("RESET ROLE")

        _entry_intent(
            cursor, pool_key, "reverse-plan-request", "reverse-plan-client",
            "ETHUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','reverse-plan-request','ETHUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reverse_reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'ETHUSDT-PERP.BINANCE','S3','runner-reverse',"
            "clock_timestamp()+interval '4 minutes')",
            (reverse_reservation["reservation_id"], pool_key),
        )
        reverse_lease = cursor.fetchone()[0]
        for denied in (
            _validate_symbol_mutation(
                cursor, reverse_lease["lease_id"], 1, "wrong-owner",
                "ETHUSDT-PERP.BINANCE", plan_order=("LEVERAGE", "MARGIN_TYPE"),
            ),
            _validate_symbol_mutation(
                cursor, reverse_lease["lease_id"], 1, "runner-reverse",
                "BTCUSDT-PERP.BINANCE", plan_order=("LEVERAGE", "MARGIN_TYPE"),
            ),
            _validate_symbol_mutation(
                cursor, reverse_lease["lease_id"], 2, "runner-reverse",
                "ETHUSDT-PERP.BINANCE", plan_order=("LEVERAGE", "MARGIN_TYPE"),
            ),
        ):
            assert denied["authorized"] is False
        reverse_first = _validate_symbol_mutation(
            cursor, reverse_lease["lease_id"], 1, "runner-reverse",
            "ETHUSDT-PERP.BINANCE", plan_order=("LEVERAGE", "MARGIN_TYPE"),
        )
        assert reverse_first["authorized"] is True
        changed_plan = _validate_symbol_mutation(
            cursor, reverse_lease["lease_id"], 1, "runner-reverse",
            "ETHUSDT-PERP.BINANCE", step_index=2,
            plan_order=("MARGIN_TYPE", "LEVERAGE"),
        )
        assert changed_plan["authorized"] is False
        reverse_second = _validate_symbol_mutation(
            cursor, reverse_lease["lease_id"], 1, "runner-reverse",
            "ETHUSDT-PERP.BINANCE", step_index=2,
            plan_order=("LEVERAGE", "MARGIN_TYPE"),
        )
        assert reverse_second["authorized"] is True
        cursor.execute("RESET ROLE")

        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "between-step-expiry", "between-step-client",
            "XRPUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','between-step-expiry','XRPUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        between_reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'XRPUSDT-PERP.BINANCE','S3','runner-between',"
            "clock_timestamp()+interval '4 minutes')",
            (between_reservation["reservation_id"], pool_key),
        )
        between_lease = cursor.fetchone()[0]
        first_step = _validate_symbol_mutation(
            cursor, between_lease["lease_id"], 1, "runner-between",
            "XRPUSDT-PERP.BINANCE", plan_order=("MARGIN_TYPE", "LEVERAGE"),
        )
        assert first_step["authorized"] is True
        assert first_step["last_validated_step"] == 1
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE symbol_risk_configuration_leases SET expires_at="
            "clock_timestamp()-interval '1 second' WHERE lease_id=%s",
            (between_lease["lease_id"],),
        )
        cursor.execute("SET ROLE strategy_user")
        expired_between = _validate_symbol_mutation(
            cursor, between_lease["lease_id"], 1, "runner-between",
            "XRPUSDT-PERP.BINANCE", step_index=2,
            plan_order=("MARGIN_TYPE", "LEVERAGE"),
        )
        assert expired_between["authorized"] is False
        assert expired_between["state"] == "RECOVERY_REQUIRED"
        cursor.execute("RESET ROLE")

        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "expired-plan-request", "expired-plan-client",
            "ADAUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','expired-plan-request','ADAUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        expired_reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'ADAUSDT-PERP.BINANCE','S3','runner-expired-plan',"
            "clock_timestamp()+interval '4 minutes')",
            (expired_reservation["reservation_id"], pool_key),
        )
        expired_lease = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE symbol_risk_configuration_leases SET expires_at="
            "clock_timestamp()-interval '1 second' WHERE lease_id=%s",
            (expired_lease["lease_id"],),
        )
        cursor.execute("SET ROLE strategy_user")
        expired = _validate_symbol_mutation(
            cursor, expired_lease["lease_id"], 1, "runner-expired-plan",
            "ADAUSDT-PERP.BINANCE",
        )
        assert expired["authorized"] is False
        assert expired["state"] == "RECOVERY_REQUIRED"
        recovery_retry = _validate_symbol_mutation(
            cursor, expired_lease["lease_id"], 1, "runner-expired-plan",
            "ADAUSDT-PERP.BINANCE",
        )
        assert recovery_retry["authorized"] is False
        assert recovery_retry["state"] == "RECOVERY_REQUIRED"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE symbol_risk_configuration_leases SET state='RELEASED' "
            "WHERE lease_id=%s", (expired_lease["lease_id"],),
        )
        cursor.execute("SET ROLE strategy_user")
        released = _validate_symbol_mutation(
            cursor, expired_lease["lease_id"], 1, "runner-expired-plan",
            "ADAUSDT-PERP.BINANCE",
        )
        assert released["authorized"] is False
        assert released["state"] == "RELEASED"
        cursor.execute("RESET ROLE")


def test_live_frozen_nonzero_buffer_increases_hold_and_protects_free_capital(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"buffer-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(
            cursor, pool_id, epoch_id, safety_buffer_pct="10.00",
            capital_policy_hash="b" * 64,
        )
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "buffer", wallet="500", fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "buffered-risk", "buffered-client",
            "BTCUSDT-PERP.BINANCE", notional="800", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','buffered-risk','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reservation = cursor.fetchone()[0]
        assert reservation["eligible"] is True
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT requested_quantity,risk_valuation_usdt FROM capital_reservations "
            "WHERE reservation_id=%s", (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == (Decimal("88"), Decimal("88"))
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT max_deployable FROM public.read_strategy_capital_snapshot(%s,'S3')",
            (pool_key,),
        )
        assert cursor.fetchone()[0] == Decimal("2")
        cursor.execute("RESET ROLE")
        _append(
            cursor, epoch_id, None, "COMMISSION", "-10",
            [_posting("STRATEGY", "S3", "COMMISSION", "-10")],
            key=f"buffer-loss-{uuid.uuid4()}",
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT max_deployable FROM public.read_strategy_capital_snapshot(%s,'S3')",
            (pool_key,),
        )
        assert cursor.fetchone()[0] == Decimal("0")
        cursor.execute("RESET ROLE")

        blocked_pool = f"house-floor-{uuid.uuid4().hex[:8]}"
        blocked_pool_id, blocked_epoch_id = _pool_epoch(cursor, blocked_pool)
        _fixed_allocation(
            cursor, blocked_pool_id, blocked_epoch_id,
            house_reserve_floor="401.000",
        )
        blocked_at = datetime.now(timezone.utc).isoformat()
        blocked_snapshot = _snapshot(
            cursor, blocked_pool_id, blocked_epoch_id, "house-floor", wallet="500",
            fetched_at=blocked_at,
        )
        _reconcile(
            cursor, blocked_epoch_id, blocked_snapshot,
            expected="500", observed="500", source_fresh_at=blocked_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, blocked_pool, "house-floor-risk", "house-floor-client",
            "ETHUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','house-floor-risk','ETHUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (blocked_pool,),
        )
        blocked = cursor.fetchone()[0]
        assert blocked["eligible"] is False
        assert "house reserve" in blocked["block_reason"].lower()
        cursor.execute("RESET ROLE")

        negative_pool = f"negative-house-{uuid.uuid4().hex[:8]}"
        negative_pool_id, negative_epoch_id = _pool_epoch(cursor, negative_pool)
        _fixed_allocation(cursor, negative_pool_id, negative_epoch_id)
        _append(
            cursor, negative_epoch_id, None, "CAPITAL_TRANSFER", "0",
            [
                _posting("HOUSE", "HOUSE/RESERVE", "CAPITAL_TRANSFER", "-401"),
                _posting("HOUSE", "HOUSE/UNATTRIBUTED", "CAPITAL_TRANSFER", "401"),
            ], key=f"negative-house-{uuid.uuid4()}",
        )
        negative_at = datetime.now(timezone.utc).isoformat()
        negative_snapshot = _snapshot(
            cursor, negative_pool_id, negative_epoch_id, "negative-house",
            wallet="500", fetched_at=negative_at,
        )
        _reconcile(
            cursor, negative_epoch_id, negative_snapshot,
            expected="500", observed="500", source_fresh_at=negative_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, negative_pool, "negative-house-risk", "negative-house-client",
            "ADAUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3','negative-house-risk','ADAUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (negative_pool,),
        )
        negative = cursor.fetchone()[0]
        assert negative["eligible"] is False
        assert "house reserve" in negative["block_reason"].lower()
        cursor.execute("RESET ROLE")


def test_live_reservation_rejects_two_day_old_authoritative_snapshot(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"stale-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "stale", wallet="500",
            fetched_at="2026-10-28 00:00:01+00",
        )
        _reconcile(cursor, epoch_id, snapshot_id, expected="500", observed="500")
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "stale-risk", "stale-client",
            "BTCUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','stale-risk','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        result = cursor.fetchone()[0]
        assert result["eligible"] is False
        assert "stale" in result["block_reason"]
        cursor.execute("RESET ROLE")

        future_at = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        future_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "future", wallet="500",
            fetched_at=future_at,
        )
        with pytest.raises(Exception, match="watermark coverage times are invalid"):
            _reconcile(
                cursor, epoch_id, future_snapshot, expected="500", observed="500",
                source_fresh_at=future_at,
            )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT max_deployable,block_reason "
            "FROM public.read_strategy_capital_snapshot(%s,'S3')", (pool_key,),
        )
        deployable, reason = cursor.fetchone()
        assert deployable is None
        assert "stale or incomplete" in reason
        _entry_intent(
            cursor, pool_key, "future-risk", "future-client",
            "ETHUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','future-risk','ETHUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        assert cursor.fetchone()[0]["eligible"] is False
        cursor.execute("RESET ROLE")


def test_live_runner_cannot_spoof_reflection_and_signed_evidence_is_required(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"reflection-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "reflection-empty", wallet="500",
            fetched_at=fresh_at, raw_payload={"open_orders": [], "positions": []},
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "reflect-request", "reflect-client",
            "BTCUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','reflect-request','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,'reflect-client')",
            (reservation["reservation_id"],),
        )
        cursor.fetchone()
        with pytest.raises(Exception, match="does not exist|permission denied"):
            cursor.execute(
                "SELECT public.mark_strategy_reservation_submitted("
                "%s,'reflect-client','reflect-venue',clock_timestamp())",
                (reservation["reservation_id"],),
            )
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'reflect-client','reflect-venue')",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "SUBMITTED"
        cursor.execute(
            "SELECT physical_headroom FROM public.read_strategy_capital_snapshot(%s,'S3')",
            (pool_key,),
        )
        before = cursor.fetchone()[0]
        with pytest.raises(Exception, match="permission denied"):
            cursor.execute(
                "SELECT public.reflect_strategy_reservation_from_reconciliation(%s)",
                (reservation["reservation_id"],),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT binance_reflected_at FROM capital_reservations WHERE reservation_id=%s",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone()[0] is None
        cursor.execute(
            "SELECT physical_headroom FROM public.read_strategy_capital_snapshot(%s,'S3')",
            (pool_key,),
        )
        assert cursor.fetchone()[0] == before
        cursor.execute("SET ROLE accounting_ingest")
        with pytest.raises(Exception, match="signed venue reflection evidence is missing"):
            cursor.execute(
                "SELECT public.reflect_strategy_reservation_from_reconciliation(%s)",
                (reservation["reservation_id"],),
            )
        cursor.execute("RESET ROLE")

        reflected_at = datetime.now(timezone.utc).isoformat()
        reflected_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "reflection-open-order", wallet="500",
            fetched_at=reflected_at,
            raw_payload={
                "open_orders": [{
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "client_order_id": "reflect-client",
                    "venue_order_id": "reflect-venue",
                    "position_side": "LONG",
                }],
                "positions": [],
            },
        )
        _reconcile(
            cursor, epoch_id, reflected_snapshot, expected="500", observed="500",
            source_fresh_at=reflected_at,
        )
        cursor.execute("SET ROLE accounting_ingest")
        cursor.execute(
            "SELECT public.reflect_strategy_reservation_from_reconciliation(%s)",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone()[0]["reflected"] is True
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT binance_reflected_at IS NOT NULL FROM capital_reservations "
            "WHERE reservation_id=%s", (reservation["reservation_id"],),
        )
        assert cursor.fetchone()[0] is True


def test_live_spot_sell_rejects_native_oversell_without_owned_lot(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"spot-reserve-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key, kind="SPOT")
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "spot-reserve", wallet=None,
            spot_free="500", spot_locked="0",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "spot-oversell", "spot-client", "BTCUSDT.BINANCE",
            side="SELL", position_side="BOTH", quantity="0.01", notional="5",
            leverage=None,
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','spot-oversell','BTCUSDT.BINANCE','BOTH','SPOT_SELL','SELL',"
            "clock_timestamp()+interval '5 minutes')", (pool_key,),
        )
        oversell = cursor.fetchone()[0]
        assert oversell["eligible"] is False
        assert "oversell" in oversell["block_reason"]
        cursor.execute("RESET ROLE")


def test_live_coordinator_finalizes_only_terminal_flat_reservations(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"terminal-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        initial_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "terminal-initial", wallet="500",
            fetched_at=fresh_at, raw_payload={"open_orders": [], "positions": []},
        )
        _reconcile(
            cursor, epoch_id, initial_snapshot, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "terminal-request", "terminal-client",
            "BTCUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','terminal-request','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,'terminal-client')",
            (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'terminal-client','terminal-venue')",
            (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT-PERP.BINANCE','terminal-client',"
            "'terminal-venue',1,1700000000000000010,1700000000000000011,%s,%s,"
            "'LONG','terminal-fill')",
            (pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'terminal-venue','terminal-fill',0.001,NULL)",
            (reservation["reservation_id"],),
        )
        filled = cursor.fetchone()[0]
        assert filled["state"] == "FILLED"
        assert Decimal(filled["committed_quantity"]) == Decimal("10")
        cursor.execute("RESET ROLE")

        flat_at = datetime.now(timezone.utc).isoformat()
        flat_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "terminal-flat", wallet="500",
            fetched_at=flat_at,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "position_side": "LONG",
                    "quantity": "0",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, flat_snapshot, expected="500", observed="500",
            source_fresh_at=flat_at, entry_authorization=False,
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="permission denied"):
            cursor.execute(
                "SELECT public.finalize_strategy_reservation_terminal(%s)",
                (reservation["reservation_id"],),
            )
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE accounting_coordinator")
        cursor.execute(
            "SELECT public.finalize_strategy_reservation_terminal(%s)",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT r.state,r.held_quantity,r.committed_quantity,c.lifecycle_state,c.active "
            "FROM capital_reservations r JOIN strategy_instrument_claims c "
            "ON c.reservation_id=r.reservation_id WHERE r.reservation_id=%s",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == (
            "RELEASED", Decimal("0"), Decimal("0"), "RELEASED", False,
        )

        _reconcile(
            cursor, epoch_id, flat_snapshot, expected="500", observed="500",
            source_fresh_at=flat_at, entry_authorization=True,
        )

        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "uncertain-request", "uncertain-client",
            "ETHUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','uncertain-request','ETHUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        uncertain = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,'uncertain-client')",
            (uncertain["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'uncertain-client','uncertain-venue')",
            (uncertain["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE accounting_coordinator")
        with pytest.raises(Exception, match="terminal signed venue evidence is incomplete"):
            cursor.execute(
                "SELECT public.finalize_strategy_reservation_terminal(%s)",
                (uncertain["reservation_id"],),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,held_quantity FROM capital_reservations WHERE reservation_id=%s",
            (uncertain["reservation_id"],),
        )
        state, held = cursor.fetchone()
        assert state == "SUBMITTED"
        assert held > 0


def test_live_conflicting_zero_and_nonzero_position_rows_never_finalize_reservation(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"position-conflict-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        initial_at = datetime.now(timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "position-conflict-initial", wallet="500",
            fetched_at=initial_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=initial_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "position-conflict-request",
            "position-conflict-client", "BTCUSDT-PERP.BINANCE",
            notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','position-conflict-request','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting("
            "%s,'position-conflict-client')", (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'position-conflict-client','position-conflict-venue')",
            (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT-PERP.BINANCE',"
            "'position-conflict-client','position-conflict-venue',1,"
            "1700000000000000100,1700000000000000101,%s,%s,'LONG',"
            "'position-conflict-fill')",
            (pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'position-conflict-venue','position-conflict-fill',0.001,NULL)",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "FILLED"
        cursor.execute("RESET ROLE")

        conflict_at = datetime.now(timezone.utc).isoformat()
        conflict = _snapshot(
            cursor, pool_id, epoch_id, "position-conflict-signed", wallet="500",
            fetched_at=conflict_at,
            raw_payload={
                "open_orders": [],
                "positions": [
                    {
                        "instrument_id": "BTCUSDT-PERP.BINANCE",
                        "position_side": "LONG", "quantity": "0",
                    },
                    {
                        "instrument_id": "BTCUSDT-PERP.BINANCE",
                        "position_side": "LONG", "quantity": "1",
                    },
                ],
            },
        )
        _reconcile(
            cursor, epoch_id, conflict, expected="500", observed="500",
            source_fresh_at=conflict_at,
        )
        cursor.execute("SET ROLE accounting_coordinator")

    writer = coordinator_repository.AccountingRepository(
        connection, revision="position-conflict-finalization",
    )
    result = writer.reconcile_capital_reservations(
        pool_id=str(pool_id), epoch_id=str(epoch_id),
    )
    assert result == {"candidates": 0, "reflected": 0, "finalized": 0}
    with connection.cursor() as cursor:
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT r.state,c.lifecycle_state,c.active "
            "FROM capital_reservations r JOIN strategy_instrument_claims c "
            "ON c.reservation_id=r.reservation_id WHERE r.reservation_id=%s",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == ("FILLED", "ACTIVE", True)


def test_live_conflicting_zero_and_nonzero_position_rows_never_release_lease(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"lease-position-conflict-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        initial_at = datetime.now(timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "lease-conflict-initial", wallet="500",
            fetched_at=initial_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=initial_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "lease-conflict-request", "lease-conflict-client",
            "SOLUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','lease-conflict-request','SOLUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'SOLUSDT-PERP.BINANCE','S3','lease-conflict-runner',"
            "clock_timestamp()+interval '4 minutes')",
            (reservation["reservation_id"], pool_key),
        )
        lease = cursor.fetchone()[0]
        assert _validate_symbol_mutation(
            cursor, lease["lease_id"], 1, "lease-conflict-runner",
            "SOLUSDT-PERP.BINANCE",
        )["state"] == "MUTATING"
        cursor.execute("RESET ROLE")

        signed_at = datetime.now(timezone.utc) + timedelta(milliseconds=500)
        signed_text = signed_at.isoformat()
        conflict = _snapshot(
            cursor, pool_id, epoch_id, "lease-position-conflict", wallet="500",
            fetched_at=signed_text,
            raw_payload={
                "open_orders": [],
                "positions": [
                    {
                        "instrument_id": "SOLUSDT-PERP.BINANCE",
                        "position_side": "LONG", "quantity": "0",
                        "leverage": "10", "margin_mode": "ISOLATED",
                    },
                    {
                        "instrument_id": "SOLUSDT-PERP.BINANCE",
                        "position_side": "LONG", "quantity": "1",
                        "leverage": "10", "margin_mode": "ISOLATED",
                    },
                ],
            },
        )
        _reconcile(
            cursor, epoch_id, conflict, expected="500", observed="500",
            source_fresh_at=signed_text,
        )
        cursor.execute("SET ROLE accounting_coordinator")

    writer = coordinator_repository.AccountingRepository(
        connection, revision="lease-position-conflict",
    )
    result = writer.reconcile_symbol_risk_configuration_leases(
        pool_id=str(pool_id), epoch_id=str(epoch_id),
        signed_readback_at=signed_at,
    )
    assert result == {"candidates": 0, "released": 0}
    with connection.cursor() as cursor:
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state FROM symbol_risk_configuration_leases WHERE lease_id=%s",
            (lease["lease_id"],),
        )
        assert cursor.fetchone() == ("MUTATING",)


def test_live_signed_futures_observation_drives_reflection_finalization_and_replay(
    accounting_journal_pg, monkeypatch,  # noqa: F811
):
    _, connection = accounting_journal_pg
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    pool_key = f"signed-futures-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        initial = _snapshot(
            cursor, pool_id, epoch_id, "signed-futures-initial", wallet="500",
            fetched_at=datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).isoformat(),
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=datetime.fromtimestamp(
                now_ms / 1000, tz=timezone.utc,
            ).isoformat(),
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "signed-request", "signed-client",
            "BTCUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','signed-request','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,'signed-client')",
            (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'signed-client','7001')", (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute("RESET ROLE")

    responses = {
        "/fapi/v2/account": {
            "multiAssetsMargin": False,
            "assets": [{
                "asset": "USDT", "walletBalance": "500",
                "updateTime": now_ms,
            }],
            "totalMarginBalance": "500", "totalUnrealizedProfit": "0",
            "availableBalance": "500",
            "positions": [{
                "symbol": "BTCUSDT", "positionSide": "LONG",
                "positionAmt": "0",
            }],
        },
        "/fapi/v1/positionSide/dual": {"dualSidePosition": True},
        "/fapi/v1/openOrders": [],
        "/fapi/v1/openAlgoOrders": [],
    }
    monkeypatch.setattr(
        venue_binance, "_source_signed_get",
        lambda _host, _key, _sign, path, _params, *, timeout: responses[path],
    )
    monkeypatch.setattr(venue_binance.time, "time", lambda: now_ms / 1000)
    uncertain_observation = venue_binance.fetch_futures_account_observation(
        api_key="key", api_secret="secret",
    )
    assert uncertain_observation is not None
    _, uncertain_result = _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id,
        observation=uncertain_observation,
    )
    assert uncertain_result == {"candidates": 0, "reflected": 0, "finalized": 0}
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT state,binance_reflected_at FROM capital_reservations "
            "WHERE reservation_id=%s", (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == ("SUBMITTED", None)

    responses["/fapi/v1/openOrders"] = [{
        "symbol": "BTCUSDT", "clientOrderId": "signed-client",
        "orderId": 7001, "side": "BUY", "positionSide": "LONG",
        "status": "NEW", "origQty": "1", "executedQty": "0",
    }]
    reflected_observation = venue_binance.fetch_futures_account_observation(
        api_key="key", api_secret="secret",
    )
    assert reflected_observation is not None
    writer, reflected_result = _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id,
        observation=reflected_observation,
    )
    assert reflected_result == {"candidates": 1, "reflected": 1, "finalized": 0}

    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT-PERP.BINANCE','signed-client',"
            "'7001',1,1700000000000000010,1700000000000000011,%s,%s,"
            "'LONG','signed-fill')", (pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'7001','signed-fill',0,NULL)", (reservation["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "FILLED"
        cursor.execute("RESET ROLE")

    responses["/fapi/v1/openOrders"] = []
    terminal_observation = venue_binance.fetch_futures_account_observation(
        api_key="key", api_secret="secret",
    )
    assert terminal_observation is not None
    restarted_writer, terminal_result = _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id,
        observation=terminal_observation,
        entry_authorization=False,
    )
    assert terminal_result == {"candidates": 1, "reflected": 0, "finalized": 1}
    assert restarted_writer.reconcile_capital_reservations(
        pool_id=str(pool_id), epoch_id=str(epoch_id),
    ) == {"candidates": 0, "reflected": 0, "finalized": 0}


def test_live_futures_fill_between_order_and_account_reads_cannot_release_early(
    accounting_journal_pg, monkeypatch,  # noqa: F811
):
    _, connection = accounting_journal_pg
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    pool_key = f"signed-race-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "signed-race-initial", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "race-request", "race-client",
            "BTCUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','race-request','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,'race-client')",
            (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'race-client','7101')", (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,ts_event,ts_init,pool_id,epoch_id,position_side) VALUES("
            "'CANCELED','TRADER','S3','BTCUSDT-PERP.BINANCE','race-client',"
            "'7101',1700000000000000010,1700000000000000011,%s,%s,'LONG')",
            (pool_id, epoch_id),
        )

    account = {
        "multiAssetsMargin": False,
        "assets": [{
            "asset": "USDT", "walletBalance": "500", "updateTime": now_ms,
        }],
        "totalMarginBalance": "500", "totalUnrealizedProfit": "0",
        "availableBalance": "500",
        "positions": [{
            "symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": "0",
        }],
    }

    def racing_signed_get(_host, _key, _sign, path, _params, *, timeout):
        if path == "/fapi/v1/openOrders":
            account["positions"][0]["positionAmt"] = "1"
            return []
        if path == "/fapi/v1/openAlgoOrders":
            return []
        if path == "/fapi/v2/account":
            return copy.deepcopy(account)
        if path == "/fapi/v1/positionSide/dual":
            return {"dualSidePosition": True}
        raise AssertionError(path)

    monkeypatch.setattr(venue_binance, "_source_signed_get", racing_signed_get)
    monkeypatch.setattr(venue_binance.time, "time", lambda: now_ms / 1000)
    observation = venue_binance.fetch_futures_account_observation(
        api_key="key", api_secret="secret",
    )
    assert observation is not None
    assert observation.positions[0].quantity == Decimal("1")
    _, result = _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id,
        observation=observation, entry_authorization=False,
    )
    assert result == {"candidates": 0, "reflected": 0, "finalized": 0}
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT state,held_quantity FROM capital_reservations "
            "WHERE reservation_id=%s", (reservation["reservation_id"],),
        )
        state, held = cursor.fetchone()
        assert state == "SUBMITTED"
        assert held > 0


def test_live_signed_spot_observation_drives_reflection_and_terminal_release(
    accounting_journal_pg, monkeypatch,  # noqa: F811
):
    _, connection = accounting_journal_pg
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    pool_key = f"signed-spot-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key, kind="SPOT")
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "signed-spot-initial", wallet=None,
            spot_free="500", spot_locked="0", fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute(
            "INSERT INTO strategy_inventory_lots("
            "pool_id,epoch_id,strategy_id,instrument_id,asset,base_quantity,"
            "cost_amount,cost_currency,remaining_base_quantity,fee_amount,"
            "client_order_id,venue_order_id,trade_id,lot_state,acquired_at) VALUES("
            "%s,%s,'S3','BTCUSDT.BINANCE','BTC',1,10,'USDT',1,0,"
            "'owned-client','owned-venue','owned-trade','OPEN',clock_timestamp())",
            (pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "spot-signed-request", "spot-signed-client",
            "BTCUSDT.BINANCE", side="SELL", position_side="BOTH",
            quantity="0.5", notional="5", leverage=None,
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','spot-signed-request','BTCUSDT.BINANCE','BOTH',"
            "'SPOT_SELL','SELL',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting("
            "%s,'spot-signed-client')", (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'spot-signed-client','8001')", (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute("RESET ROLE")

    responses = {
        "/api/v3/account": {
            "uid": 42, "updateTime": now_ms,
            "balances": [
                {"asset": "USDT", "free": "500", "locked": "0"},
                {"asset": "BTC", "free": "0.5", "locked": "0.5"},
            ],
        },
        "/api/v3/openOrders": [{
            "symbol": "BTCUSDT", "clientOrderId": "spot-signed-client",
            "orderId": 8001, "side": "SELL", "status": "NEW",
            "origQty": "0.5", "executedQty": "0",
        }],
    }
    monkeypatch.setattr(
        venue_binance, "_source_signed_get",
        lambda _host, _key, _sign, path, _params, *, timeout: responses[path],
    )
    monkeypatch.setattr(venue_binance.time, "time", lambda: now_ms / 1000)
    reflected_observation = venue_binance.fetch_spot_account_observation(
        api_key="key", api_secret="secret",
    )
    assert reflected_observation is not None
    _, reflected_result = _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id,
        observation=reflected_observation,
    )
    assert reflected_result == {"candidates": 1, "reflected": 1, "finalized": 0}

    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT.BINANCE','spot-signed-client',"
            "'8001',0.5,1700000000000000010,1700000000000000011,%s,%s,"
            "'BOTH','spot-signed-fill')", (pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'8001','spot-signed-fill',0,NULL)",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "FILLED"
        cursor.execute("RESET ROLE")

    responses["/api/v3/account"]["balances"][1] = {
        "asset": "BTC", "free": "0.5", "locked": "0",
    }
    responses["/api/v3/openOrders"] = []
    terminal_observation = venue_binance.fetch_spot_account_observation(
        api_key="key", api_secret="secret",
    )
    assert terminal_observation is not None
    _, terminal_result = _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id,
        observation=terminal_observation, entry_authorization=False,
    )
    assert terminal_result == {"candidates": 1, "reflected": 0, "finalized": 1}


def test_live_signed_spot_buy_fill_retains_commitment_but_no_fill_cancel_releases(
    accounting_journal_pg, monkeypatch,  # noqa: F811
):
    """A filled BUY remains occupied until exact linked reduction evidence exists."""
    _, connection = accounting_journal_pg
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    pool_key = f"spot-buy-retain-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key, kind="SPOT")
        _fixed_allocation(cursor, pool_id, epoch_id)
        s4_opening = _append(
            cursor, epoch_id, None, "OPENING_ALLOCATION", "0",
            [
                _posting("STRATEGY", "S4", "OPENING_ALLOCATION", "100"),
                _posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "-100"),
            ],
            key=f"spot-buy-s4-opening-{uuid.uuid4()}",
        )
        cursor.execute("SET LOCAL nt.accounting_reset_allocation_activation='on'")
        cursor.execute(
            "INSERT INTO strategy_capital_allocations("
            "pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
            "allocation_config_hash,allocation_basis,activation_state,"
            "activation_journal_event_id,opening_allocation,approved_capital_transfers,"
            "frozen_safety_buffer_pct,capital_policy_hash,effective_at,activated_at,"
            "actor,reason,audit_identity) VALUES("
            "%s,%s,%s,'S4',NULL,1,%s,'FIXED_AMOUNT','ACTIVE',%s,100,0,0,%s,"
            "clock_timestamp(),clock_timestamp(),'operator','fixed reset',%s)",
            (
                pool_id, epoch_id, pool_key, "a" * 64, s4_opening, "b" * 64,
                f"fixed-s4:{uuid.uuid4()}",
            ),
        )
        fresh_at = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "spot-buy-retain-initial", wallet=None,
            spot_free="500", spot_locked="0", fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        reservations = {}
        for label, instrument in (
            ("filled", "BTCUSDT.BINANCE"),
            ("canceled", "ETHUSDT.BINANCE"),
        ):
            _entry_intent(
                cursor, pool_key, f"spot-buy-{label}", f"spot-buy-{label}-client",
                instrument, side="BUY", position_side="BOTH",
                quantity="0.01", notional="5", leverage=None,
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'BOTH','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, f"spot-buy-{label}", instrument),
            )
            reservations[label] = cursor.fetchone()[0]
            cursor.execute(
                "SELECT public.mark_strategy_reservation_submitting(%s,%s)",
                (
                    reservations[label]["reservation_id"],
                    f"spot-buy-{label}-client",
                ),
            )
            cursor.fetchone()
            cursor.execute(
                "SELECT public.mark_strategy_reservation_submitted(%s,%s,%s)",
                (
                    reservations[label]["reservation_id"],
                    f"spot-buy-{label}-client",
                    "8201" if label == "filled" else "8202",
                ),
            )
            cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id,venue_trade_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT.BINANCE','spot-buy-filled-client',"
            "'8201',0.01,1700000000000000010,1700000000000000011,%s,%s,"
            "'BOTH','spot-buy-fill','spot-buy-trade') RETURNING id",
            (pool_id, epoch_id),
        )
        buy_fill_id = cursor.fetchone()[0]
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,ts_event,ts_init,pool_id,epoch_id,position_side) VALUES("
            "'CANCELED','TRADER','S3','ETHUSDT.BINANCE',"
            "'spot-buy-canceled-client','8202',1700000000000000012,"
            "1700000000000000013,%s,%s,'BOTH')", (pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'8201','spot-buy-fill',0,NULL)",
            (reservations["filled"]["reservation_id"],),
        )
        consumed = cursor.fetchone()[0]
        assert consumed["state"] == "FILLED"
        assert Decimal(consumed["committed_quantity"]) == Decimal("5")
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT public.record_strategy_spot_buy_lot("
            "%s,%s,%s,'S3','BTCUSDT.BINANCE','BTC',0.01,5,0,'USDT','USDT',"
            "'spot-buy-filled-client','8201','spot-buy-trade',clock_timestamp())",
            (pool_id, epoch_id, buy_fill_id),
        )
        cursor.fetchone()

    responses = {
        "/api/v3/account": {
            "uid": 42, "updateTime": now_ms,
            "balances": [
                {"asset": "USDT", "free": "495", "locked": "0"},
                {"asset": "BTC", "free": "0.01", "locked": "0"},
                {"asset": "ETH", "free": "0", "locked": "0"},
            ],
        },
        "/api/v3/openOrders": [],
    }
    monkeypatch.setattr(
        venue_binance, "_source_signed_get",
        lambda _host, _key, _sign, path, _params, *, timeout: responses[path],
    )
    monkeypatch.setattr(venue_binance.time, "time", lambda: now_ms / 1000)
    observation = venue_binance.fetch_spot_account_observation(
        api_key="key", api_secret="secret",
    )
    assert observation is not None
    writer, result = _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id,
        observation=observation, entry_authorization=True,
        expected_amount=Decimal("495"), observed_amount=Decimal("495"),
    )
    assert result == {"candidates": 2, "reflected": 1, "finalized": 1}
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.state,r.held_quantity,r.committed_quantity,r.binance_reflected_at,"
            "c.lifecycle_state,c.active "
            "FROM capital_reservations r JOIN strategy_instrument_claims c "
            "ON c.reservation_id=r.reservation_id WHERE r.reservation_id=%s",
            (reservations["filled"]["reservation_id"],),
        )
        filled_state = cursor.fetchone()
        assert filled_state[:3] == ("FILLED", Decimal("0"), Decimal("5"))
        assert filled_state[3] is not None
        assert filled_state[4:] == ("ACTIVE", True)
        cursor.execute(
            "SELECT r.state,c.lifecycle_state,c.active "
            "FROM capital_reservations r JOIN strategy_instrument_claims c "
            "ON c.reservation_id=r.reservation_id WHERE r.reservation_id=%s",
            (reservations["canceled"]["reservation_id"],),
        )
        assert cursor.fetchone() == ("RELEASED", "RELEASED", False)
        cursor.execute(
            "SELECT physical_headroom,max_deployable FROM "
            "public.read_strategy_capital_snapshot(%s,'S4')", (pool_key,),
        )
        assert cursor.fetchone() == (Decimal("495"), Decimal("100"))
    assert writer.reconcile_capital_reservations(
        pool_id=str(pool_id), epoch_id=str(epoch_id),
    ) == {"candidates": 0, "reflected": 0, "finalized": 0}


def test_live_partial_spot_buy_terminal_releases_only_obsolete_held_remainder(
    accounting_journal_pg, monkeypatch,  # noqa: F811
):
    _, connection = accounting_journal_pg
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    pool_key = f"spot-buy-partial-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key, kind="SPOT")
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "spot-buy-partial-initial", wallet=None,
            spot_free="500", spot_locked="0", fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "spot-buy-partial", "spot-buy-partial-client",
            "BTCUSDT.BINANCE", side="BUY", position_side="BOTH",
            quantity="0.02", notional="10", leverage=None,
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','spot-buy-partial','BTCUSDT.BINANCE','BOTH',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting("
            "%s,'spot-buy-partial-client')", (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'spot-buy-partial-client','8301')",
            (reservation["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT.BINANCE','spot-buy-partial-client',"
            "'8301',0.01,1700000000000000020,1700000000000000021,%s,%s,"
            "'BOTH','spot-buy-partial-fill')", (pool_id, epoch_id),
        )
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,ts_event,ts_init,pool_id,epoch_id,position_side) VALUES("
            "'CANCELED','TRADER','S3','BTCUSDT.BINANCE',"
            "'spot-buy-partial-client','8301',1700000000000000022,"
            "1700000000000000023,%s,%s,'BOTH')", (pool_id, epoch_id),
        )

    responses = {
        "/api/v3/account": {
            "uid": 42, "updateTime": now_ms,
            "balances": [
                {"asset": "USDT", "free": "495", "locked": "0"},
                {"asset": "BTC", "free": "0.01", "locked": "0"},
            ],
        },
        "/api/v3/openOrders": [],
    }
    monkeypatch.setattr(
        venue_binance, "_source_signed_get",
        lambda _host, _key, _sign, path, _params, *, timeout: responses[path],
    )
    monkeypatch.setattr(venue_binance.time, "time", lambda: now_ms / 1000)
    observation = venue_binance.fetch_spot_account_observation(
        api_key="key", api_secret="secret",
    )
    writer, result = _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id,
        observation=observation, entry_authorization=False,
        expected_amount=Decimal("495"), observed_amount=Decimal("495"),
    )
    assert result == {"candidates": 0, "reflected": 0, "finalized": 0}
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.state,r.held_quantity,r.committed_quantity,c.lifecycle_state,c.active "
            "FROM capital_reservations r JOIN strategy_instrument_claims c "
            "ON c.reservation_id=r.reservation_id WHERE r.reservation_id=%s",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == (
            "SUBMITTED", Decimal("10"), Decimal("0"), "ACTIVE", True,
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'8301','spot-buy-partial-fill',0,NULL)",
            (reservation["reservation_id"],),
        )
        partial = cursor.fetchone()[0]
        assert partial["state"] == "PARTIALLY_FILLED"
        assert Decimal(partial["held_quantity"]) == Decimal("5")
        assert Decimal(partial["committed_quantity"]) == Decimal("5")
        cursor.execute("RESET ROLE")
    assert writer.reconcile_capital_reservations(
        pool_id=str(pool_id), epoch_id=str(epoch_id),
    ) == {"candidates": 1, "reflected": 0, "finalized": 1}
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.state,r.held_quantity,r.committed_quantity,"
            "c.lifecycle_state,c.active FROM capital_reservations r "
            "JOIN strategy_instrument_claims c ON c.reservation_id=r.reservation_id "
            "WHERE r.reservation_id=%s", (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == (
            "FILLED", Decimal("0"), Decimal("5"), "ACTIVE", True,
        )
    assert writer.reconcile_capital_reservations(
        pool_id=str(pool_id), epoch_id=str(epoch_id),
    ) == {"candidates": 0, "reflected": 0, "finalized": 0}


def test_live_spot_buy_reflection_requires_account_wide_asset_conservation(
    accounting_journal_pg, monkeypatch,  # noqa: F811
):
    _, connection = accounting_journal_pg
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    pool_key = f"spot-conservation-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key, kind="SPOT")
        _fixed_allocation(cursor, pool_id, epoch_id)
        s4_opening = _append(
            cursor, epoch_id, None, "OPENING_ALLOCATION", "0",
            [
                _posting("STRATEGY", "S4", "OPENING_ALLOCATION", "100"),
                _posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "-100"),
            ], key=f"spot-conservation-s4-{uuid.uuid4()}",
        )
        cursor.execute("SET LOCAL nt.accounting_reset_allocation_activation='on'")
        cursor.execute(
            "INSERT INTO strategy_capital_allocations("
            "pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
            "allocation_config_hash,allocation_basis,activation_state,"
            "activation_journal_event_id,opening_allocation,approved_capital_transfers,"
            "frozen_safety_buffer_pct,capital_policy_hash,effective_at,activated_at,"
            "actor,reason,audit_identity) VALUES("
            "%s,%s,%s,'S4',NULL,1,%s,'FIXED_AMOUNT','ACTIVE',%s,100,0,0,%s,"
            "clock_timestamp(),clock_timestamp(),'operator','fixed reset',%s)",
            (
                pool_id, epoch_id, pool_key, "a" * 64, s4_opening, "b" * 64,
                f"fixed-s4:{uuid.uuid4()}",
            ),
        )
        _append(
            cursor, epoch_id, None, "CAPITAL_TRANSFER", "0",
            [
                _posting(
                    "HOUSE", "HOUSE/INVENTORY:BTC", "CAPITAL_TRANSFER", "-0.01",
                    asset="BTC",
                ),
                _posting(
                    "HOUSE", "HOUSE/UNALLOCATED_ASSETS", "CAPITAL_TRANSFER", "0.01",
                    asset="BTC",
                ),
            ], key=f"spot-conservation-house-btc-{uuid.uuid4()}", asset="BTC",
        )
        initial_at = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "spot-conservation-initial", wallet=None,
            spot_free="500", spot_locked="0", fetched_at=initial_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=initial_at,
        )
        reservations = {}
        unmaterialized_lot = None
        for strategy_id, label, instrument, venue_order_id, materialize in (
            ("S3", "s3", "BTCUSDT.BINANCE", "8601", True),
            ("S4", "s4", "BTCFDUSD.BINANCE", "8602", True),
            ("S3", "s3-pending", "BTCTUSD.BINANCE", "8603", False),
        ):
            cursor.execute("SET ROLE strategy_user")
            _entry_intent(
                cursor, pool_key, f"spot-conservation-{label}",
                f"spot-conservation-{label}-client", instrument,
                side="BUY", position_side="BOTH", quantity="0.01", notional="5",
                leverage=None, strategy_id=strategy_id,
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,%s,%s,%s,'BOTH','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, strategy_id, f"spot-conservation-{label}", instrument),
            )
            reservations[label] = cursor.fetchone()[0]
            cursor.execute(
                "SELECT public.mark_strategy_reservation_submitting(%s,%s)",
                (
                    reservations[label]["reservation_id"],
                    f"spot-conservation-{label}-client",
                ),
            )
            cursor.fetchone()
            cursor.execute(
                "SELECT public.mark_strategy_reservation_submitted(%s,%s,%s)",
                (
                    reservations[label]["reservation_id"],
                    f"spot-conservation-{label}-client", venue_order_id,
                ),
            )
            cursor.fetchone()
            cursor.execute("RESET ROLE")
            cursor.execute(
                "INSERT INTO order_events("
                "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
                "position_side,venue_fill_id,venue_trade_id) VALUES("
                "'FILLED','TRADER',%s,%s,%s,%s,0.01,1700000000000000100,"
                "1700000000000000101,%s,%s,'BOTH',%s,%s) RETURNING id",
                (
                    strategy_id, instrument, f"spot-conservation-{label}-client",
                    venue_order_id, pool_id, epoch_id,
                    f"spot-conservation-{label}-fill",
                    f"spot-conservation-{label}-trade",
                ),
            )
            fill_id = cursor.fetchone()[0]
            cursor.execute("SET ROLE strategy_user")
            cursor.execute(
                "SELECT public.consume_strategy_reservation(%s,%s,%s,0,NULL)",
                (
                    reservations[label]["reservation_id"], venue_order_id,
                    f"spot-conservation-{label}-fill",
                ),
            )
            assert cursor.fetchone()[0]["state"] == "FILLED"
            cursor.execute("RESET ROLE")
            lot_args = (
                pool_id, epoch_id, fill_id, strategy_id, instrument,
                f"spot-conservation-{label}-client", venue_order_id,
                f"spot-conservation-{label}-trade",
            )
            if materialize:
                cursor.execute(
                    "SELECT public.record_strategy_spot_buy_lot("
                    "%s,%s,%s,%s,%s,'BTC',0.01,5,0,'USDT','USDT',%s,%s,%s,"
                    "clock_timestamp())", lot_args,
                )
                cursor.fetchone()
            else:
                unmaterialized_lot = lot_args

    responses = {
        "/api/v3/account": {
            "uid": 42, "updateTime": now_ms,
            "balances": [
                {"asset": "USDT", "free": "490", "locked": "0"},
                {"asset": "BTC", "free": "0.02", "locked": "0"},
            ],
        },
        "/api/v3/openOrders": [],
    }
    monkeypatch.setattr(
        venue_binance, "_source_signed_get",
        lambda _host, _key, _sign, path, _params, *, timeout: responses[path],
    )
    monkeypatch.setattr(venue_binance.time, "time", lambda: now_ms / 1000)
    insufficient = venue_binance.fetch_spot_account_observation(
        api_key="key", api_secret="secret",
    )
    assert insufficient is not None
    writer, first_result = _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id, observation=insufficient,
        entry_authorization=True, expected_amount=Decimal("490"),
        observed_amount=Decimal("490"),
    )
    assert first_result == {"candidates": 0, "reflected": 0, "finalized": 0}
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM capital_reservations WHERE pool_id=%s "
            "AND binance_reflected_at IS NOT NULL", (pool_id,),
        )
        assert cursor.fetchone()[0] == 0

    responses["/api/v3/account"]["balances"][1]["free"] = "0.04"
    sufficient = venue_binance.fetch_spot_account_observation(
        api_key="key", api_secret="secret",
    )
    assert sufficient is not None
    _, second_result = _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id, observation=sufficient,
        entry_authorization=True, expected_amount=Decimal("490"),
        observed_amount=Decimal("490"),
    )
    assert second_result == {"candidates": 2, "reflected": 2, "finalized": 0}
    assert unmaterialized_lot is not None
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT public.record_strategy_spot_buy_lot("
            "%s,%s,%s,%s,%s,'BTC',0.01,5,0,'USDT','USDT',%s,%s,%s,"
            "clock_timestamp())", unmaterialized_lot,
        )
        cursor.fetchone()
    assert writer.reconcile_capital_reservations(
        pool_id=str(pool_id), epoch_id=str(epoch_id),
    ) == {"candidates": 1, "reflected": 1, "finalized": 0}
    assert writer.reconcile_capital_reservations(
        pool_id=str(pool_id), epoch_id=str(epoch_id),
    ) == {"candidates": 0, "reflected": 0, "finalized": 0}


def test_live_exact_spot_reduction_releases_linked_buy_commitment_once(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"spot-linked-exit-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key, kind="SPOT")
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "spot-linked-exit", wallet=None,
            spot_free="500", spot_locked="0", fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "linked-buy", "linked-buy-client",
            "BTCUSDT.BINANCE", side="BUY", position_side="BOTH",
            quantity="1", notional="10", leverage=None,
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','linked-buy','BTCUSDT.BINANCE','BOTH',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        buy = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,'linked-buy-client')",
            (buy["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'linked-buy-client','8401')", (buy["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id,venue_trade_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT.BINANCE','linked-buy-client','8401',"
            "1,1700000000000000030,1700000000000000031,%s,%s,'BOTH',"
            "'linked-buy-fill','linked-buy-trade') RETURNING id",
            (pool_id, epoch_id),
        )
        buy_fill_id = cursor.fetchone()[0]
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'8401','linked-buy-fill',0,NULL)", (buy["reservation_id"],),
        )
        assert Decimal(cursor.fetchone()[0]["committed_quantity"]) == Decimal("10")
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT public.record_strategy_spot_buy_lot("
            "%s,%s,%s,'S3','BTCUSDT.BINANCE','BTC',1,10,0,'USDT','USDT',"
            "'linked-buy-client','8401','linked-buy-trade',clock_timestamp())",
            (pool_id, epoch_id, buy_fill_id),
        )
        cursor.fetchone()

        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.begin_strategy_instrument_claim_release(%s)",
            (buy["reservation_id"],),
        )
        release_begin = cursor.fetchone()[0]
        assert release_begin["claim_state"] == "RELEASING"
        _entry_intent(
            cursor, pool_key, "linked-sell", "linked-sell-client",
            "BTCUSDT.BINANCE", side="SELL", position_side="BOTH",
            quantity="1", notional="12", leverage=None,
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','linked-sell','BTCUSDT.BINANCE','BOTH',"
            "'SPOT_SELL','SELL',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        sell = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,'linked-sell-client')",
            (sell["reservation_id"],),
        )
        submitting = cursor.fetchone()[0]
        assert submitting["claim_id"] == release_begin["claim_id"]
        assert submitting["claim_state"] == "RELEASING"
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'linked-sell-client','8402')", (sell["reservation_id"],),
        )
        cursor.fetchone()
        cursor.execute(
            "SELECT reservation_id FROM public.read_strategy_reservation_bootstrap("
            "%s,'S3') ORDER BY reservation_id", (pool_key,),
        )
        assert {row[0] for row in cursor.fetchall()} == {
            buy["reservation_id"], sell["reservation_id"],
        }
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id,venue_trade_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT.BINANCE','linked-sell-client','8402',"
            "1,1700000000000000032,1700000000000000033,%s,%s,'BOTH',"
            "'linked-sell-fill','linked-sell-trade') RETURNING id",
            (pool_id, epoch_id),
        )
        sell_fill_id = cursor.fetchone()[0]
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'8402','linked-sell-fill',0,NULL)", (sell["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "FILLED"
        with pytest.raises(Exception, match="permission denied"):
            cursor.execute(
                "SELECT public.release_spot_buy_commitments_from_reduction(%s,%s,%s)",
                (pool_id, epoch_id, sell_fill_id),
            )
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE accounting_manager")
        with pytest.raises(Exception, match="permission denied"):
            cursor.execute(
                "SELECT public.release_spot_buy_commitments_from_reduction(%s,%s,%s)",
                (pool_id, epoch_id, sell_fill_id),
            )
        cursor.execute("RESET ROLE")

    writer = coordinator_repository.AccountingRepository(
        connection, revision="spot-linked-release-test",
    )
    sold_cost = writer.consume_strategy_spot_lots(
        epoch_id=str(epoch_id),
        trade=SimpleNamespace(
            base_asset="BTC", trade_id="linked-sell-trade",
            event_time_ms=1_700_000_000_000, commission=Decimal("0"),
        ),
        evidence={
            "pool_id": str(pool_id), "order_event_id": sell_fill_id,
            "strategy_id": "S3", "instrument_id": "BTCUSDT.BINANCE",
            "client_order_id": "linked-sell-client", "venue_order_id": "8402",
        },
        base_quantity=Decimal("1"),
    )
    assert sold_cost == Decimal("10")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.state,r.committed_quantity,c.lifecycle_state,c.active,"
            "jsonb_path_query_array(r.consumed_fill_evidence,"
            " '$[*] ? (@.evidence_kind == \"SPOT_REDUCTION_RELEASE\")') "
            "FROM capital_reservations r JOIN strategy_instrument_claims c "
            "ON c.reservation_id=r.reservation_id WHERE r.reservation_id=%s",
            (buy["reservation_id"],),
        )
        state, committed, claim_state, active, releases = cursor.fetchone()
        assert (state, committed, claim_state, active) == (
            "RELEASED", Decimal("0"), "RELEASED", False,
        )
        assert len(releases) == 1
        cursor.execute("SET ROLE accounting_coordinator")
        cursor.execute(
            "SELECT public.release_spot_buy_commitments_from_reduction(%s,%s,%s)",
            (pool_id, epoch_id, sell_fill_id),
        )
        replay = cursor.fetchone()[0]
        assert replay["replayed"] is True
        assert Decimal(replay["released_commitment"]) == Decimal("0")
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','linked-sell','BTCUSDT.BINANCE','BOTH',"
            "'SPOT_SELL','SELL',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        assert cursor.fetchone()[0]["reservation_id"] == sell["reservation_id"]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*) FROM strategy_instrument_claims WHERE epoch_id=%s "
            "AND instrument_id='BTCUSDT.BINANCE' AND active", (epoch_id,),
        )
        assert cursor.fetchone()[0] == 0


def test_live_split_spot_reductions_exhaust_exact_linked_commitment_without_residue(
    accounting_journal_pg,  # noqa: F811
):
    """Final immutable root-lot exhaustion absorbs 18dp proportional residue."""
    _, connection = accounting_journal_pg
    pool_key = f"spot-split-exit-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key, kind="SPOT")
        _fixed_allocation(cursor, pool_id, epoch_id)
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id,venue_trade_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT.BINANCE','split-buy-client','8451',"
            "3,1700000000000000034,1700000000000000035,%s,%s,'BOTH',"
            "'split-buy-fill','split-buy-trade') RETURNING id",
            (pool_id, epoch_id),
        )
        buy_fill_id = cursor.fetchone()[0]
        buy_claim_id = str(uuid.uuid4())
        cursor.execute("BEGIN")
        cursor.execute(
            "INSERT INTO capital_reservations("
            "claim_id,pool_id,epoch_id,pool_key,strategy_id,request_id,instrument_id,"
            "position_side,order_class,side,reservation_asset,requested_quantity,"
            "approved_quantity,held_quantity,committed_quantity,risk_valuation_usdt,"
            "risk_valuation_at,state,client_order_id,venue_order_id,"
            "consumed_fill_evidence,expires_at) VALUES("
            "%s,%s,%s,%s,'S3','split-buy','BTCUSDT.BINANCE','BOTH',"
            "'ENTRY_INCREASE','BUY','USDT',7,7,0,7,7,clock_timestamp(),'FILLED',"
            "'split-buy-client','8451',jsonb_build_array(jsonb_build_object("
            "'order_event_id',%s,'venue_fill_id','split-buy-fill',"
            "'filled_quantity','3','consumed_requirement','7')),"
            "clock_timestamp()+interval '5 minutes') RETURNING reservation_id",
            (buy_claim_id, pool_id, epoch_id, pool_key, buy_fill_id),
        )
        buy_reservation_id = cursor.fetchone()[0]
        cursor.execute(
            "INSERT INTO strategy_instrument_claims("
            "claim_id,strategy_id,instrument_id,account_type,venue,source,active,updated_at,"
            "note,request_id,pool_key,epoch_id,position_side,venue_position_id,"
            "reservation_id,lifecycle_state,created_at) VALUES("
            "%s,'S3','BTCUSDT.BINANCE','spot','BINANCE','test',true,clock_timestamp(),"
            "'split precision','split-buy',%s,%s,'BOTH',NULL,%s,"
            "'ACTIVE',clock_timestamp())",
            (buy_claim_id, pool_key, epoch_id, buy_reservation_id),
        )
        cursor.execute("COMMIT")
        cursor.execute(
            "INSERT INTO strategy_inventory_lots("
            "pool_id,epoch_id,strategy_id,instrument_id,asset,base_quantity,"
            "cost_amount,cost_currency,remaining_base_quantity,fee_amount,"
            "client_order_id,venue_order_id,trade_id,order_event_id,lot_state,"
            "acquired_at) VALUES("
            "%s,%s,'S3','BTCUSDT.BINANCE','BTC',3,7,'USDT',3,0,"
            "'split-buy-client','8451','split-buy-trade',%s,'OPEN',"
            "clock_timestamp()) RETURNING lot_id",
            (pool_id, epoch_id, buy_fill_id),
        )
        predecessor_lot_id = cursor.fetchone()[0]

        expected_committed = (
            Decimal("4.666666666666666667"),
            Decimal("2.333333333333333334"),
            Decimal("0"),
        )
        expected_released = (
            Decimal("2.333333333333333333"),
            Decimal("2.333333333333333333"),
            Decimal("2.333333333333333334"),
        )
        for index, (remaining, committed, released) in enumerate(
            zip((Decimal("2"), Decimal("1"), Decimal("0")),
                expected_committed, expected_released),
            start=1,
        ):
            cursor.execute(
                "INSERT INTO order_events("
                "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
                "position_side,venue_fill_id,venue_trade_id) VALUES("
                "'FILLED','TRADER','S3','BTCUSDT.BINANCE',%s,%s,1,%s,%s,%s,%s,"
                "'BOTH',%s,%s) RETURNING id",
                (
                    f"split-sell-client-{index}", f"845{index + 1}",
                    1700000000000000035 + index * 2,
                    1700000000000000036 + index * 2,
                    pool_id, epoch_id, f"split-sell-fill-{index}",
                    f"split-sell-trade-{index}",
                ),
            )
            sell_fill_id = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO capital_reservations("
                "claim_id,pool_id,epoch_id,pool_key,strategy_id,request_id,instrument_id,"
                "position_side,order_class,side,reservation_asset,requested_quantity,"
                "approved_quantity,held_quantity,committed_quantity,risk_valuation_usdt,"
                "risk_valuation_at,state,client_order_id,venue_order_id,"
                "consumed_fill_evidence,expires_at) VALUES("
                "%s,%s,%s,%s,'S3',%s,'BTCUSDT.BINANCE','BOTH','SPOT_SELL','SELL',"
                "'BTC',1,1,0,1,1,clock_timestamp(),'FILLED',%s,%s,"
                "jsonb_build_array(jsonb_build_object('order_event_id',%s,"
                "'venue_fill_id',%s,'filled_quantity','1',"
                "'consumed_requirement','1')),clock_timestamp()+interval '5 minutes')",
                (
                    buy_claim_id, pool_id, epoch_id, pool_key, f"split-sell-{index}",
                    f"split-sell-client-{index}", f"845{index + 1}",
                    sell_fill_id, f"split-sell-fill-{index}",
                ),
            )
            cursor.execute(
                "INSERT INTO strategy_inventory_lots("
                "pool_id,epoch_id,strategy_id,instrument_id,asset,base_quantity,"
                "cost_amount,cost_currency,remaining_base_quantity,"
                "remaining_cost_amount,consumed_cost_amount,fee_amount,"
                "client_order_id,venue_order_id,trade_id,order_event_id,"
                "supersedes_lot_id,lot_state,acquired_at) VALUES("
                "%s,%s,'S3','BTCUSDT.BINANCE','BTC',3,7,'USDT',%s,%s,1,0,"
                "%s,%s,%s,%s,%s,%s,clock_timestamp()) RETURNING lot_id",
                (
                    pool_id, epoch_id, remaining, remaining,
                    f"split-sell-client-{index}", f"845{index + 1}",
                    f"split-sell-trade-{index}:{predecessor_lot_id}",
                    sell_fill_id, predecessor_lot_id,
                    "CLOSED" if remaining == 0 else "OPEN",
                ),
            )
            predecessor_lot_id = cursor.fetchone()[0]
            cursor.execute("SET ROLE accounting_coordinator")
            cursor.execute(
                "SELECT public.release_spot_buy_commitments_from_reduction(%s,%s,%s)",
                (pool_id, epoch_id, sell_fill_id),
            )
            result = cursor.fetchone()[0]
            assert result["replayed"] is False
            cursor.execute(
                "SELECT public.release_spot_buy_commitments_from_reduction(%s,%s,%s)",
                (pool_id, epoch_id, sell_fill_id),
            )
            replay = cursor.fetchone()[0]
            assert replay["replayed"] is True
            assert Decimal(replay["released_commitment"]) == Decimal("0")
            cursor.execute("RESET ROLE")
            cursor.execute(
                "SELECT state,committed_quantity,"
                "consumed_fill_evidence->-1->>'released_commitment' "
                "FROM capital_reservations "
                "WHERE reservation_id=%s", (buy_reservation_id,),
            )
            state, actual_committed, actual_released = cursor.fetchone()
            assert actual_committed == committed
            assert Decimal(actual_released) == released
            assert state == ("RELEASED" if committed == 0 else "FILLED")

        cursor.execute(
            "SELECT lifecycle_state,active FROM strategy_instrument_claims "
            "WHERE reservation_id=%s", (buy_reservation_id,),
        )
        assert cursor.fetchone() == ("RELEASED", False)


def test_live_spot_reduction_over_release_conflict_is_atomic(
    accounting_journal_pg,  # noqa: F811
):
    """Persisted reduction evidence cannot consume more than current occupancy."""
    _, connection = accounting_journal_pg
    pool_key = f"spot-release-conflict-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key, kind="SPOT")
        _fixed_allocation(cursor, pool_id, epoch_id)
        buy_claim_id = str(uuid.uuid4())
        cursor.execute("BEGIN")
        cursor.execute(
            "INSERT INTO capital_reservations("
            "claim_id,pool_id,epoch_id,pool_key,strategy_id,request_id,instrument_id,"
            "position_side,order_class,side,reservation_asset,requested_quantity,"
            "approved_quantity,held_quantity,committed_quantity,risk_valuation_usdt,"
            "risk_valuation_at,state,client_order_id,venue_order_id,"
            "consumed_fill_evidence,expires_at) VALUES("
            "%s,%s,%s,%s,'S3','conflict-buy','BTCUSDT.BINANCE','BOTH',"
            "'ENTRY_INCREASE','BUY','USDT',10,10,0,1,10,clock_timestamp(),'FILLED',"
            "'conflict-buy-client','8501',"
            "jsonb_build_array(jsonb_build_object('order_event_id',900001,"
            "'venue_fill_id','conflict-buy-fill','filled_quantity','1',"
            "'consumed_requirement','10')),clock_timestamp()+interval '5 minutes') "
            "RETURNING reservation_id", (buy_claim_id, pool_id, epoch_id, pool_key),
        )
        buy_id = cursor.fetchone()[0]
        cursor.execute(
            "INSERT INTO strategy_instrument_claims("
            "claim_id,strategy_id,instrument_id,account_type,venue,source,active,updated_at,"
            "note,request_id,pool_key,epoch_id,position_side,venue_position_id,"
            "reservation_id,lifecycle_state,created_at) VALUES("
            "%s,'S3','BTCUSDT.BINANCE','spot','BINANCE','test',true,clock_timestamp(),"
            "'conflict','conflict-buy',%s,%s,'BOTH',NULL,%s,"
            "'ACTIVE',clock_timestamp())", (buy_claim_id, pool_key, epoch_id, buy_id),
        )
        cursor.execute("COMMIT")
        cursor.execute(
            "INSERT INTO order_events(id,event_type,trader_id,strategy_id,instrument_id,"
            "client_order_id,venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id,venue_trade_id) OVERRIDING SYSTEM VALUE VALUES("
            "900001,'FILLED','TRADER','S3','BTCUSDT.BINANCE','conflict-buy-client',"
            "'8501',1,1700000000000000040,1700000000000000041,%s,%s,'BOTH',"
            "'conflict-buy-fill','conflict-buy-trade')", (pool_id, epoch_id),
        )
        cursor.execute(
            "INSERT INTO strategy_inventory_lots("
            "pool_id,epoch_id,strategy_id,instrument_id,asset,base_quantity,cost_amount,"
            "cost_currency,remaining_base_quantity,fee_amount,client_order_id,"
            "venue_order_id,trade_id,order_event_id,lot_state,acquired_at) VALUES("
            "%s,%s,'S3','BTCUSDT.BINANCE','BTC',1,10,'USDT',1,0,"
            "'conflict-buy-client','8501','conflict-buy-trade',900001,'OPEN',"
            "clock_timestamp()) RETURNING lot_id", (pool_id, epoch_id),
        )
        root_lot_id = cursor.fetchone()[0]
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,position_side,"
            "venue_fill_id,venue_trade_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT.BINANCE','conflict-sell-client','8502',"
            "1,1700000000000000042,1700000000000000043,%s,%s,'BOTH',"
            "'conflict-sell-fill','conflict-sell-trade') RETURNING id",
            (pool_id, epoch_id),
        )
        sell_fill_id = cursor.fetchone()[0]
        cursor.execute(
            "INSERT INTO capital_reservations("
            "claim_id,pool_id,epoch_id,pool_key,strategy_id,request_id,instrument_id,"
            "position_side,order_class,side,reservation_asset,requested_quantity,"
            "approved_quantity,held_quantity,committed_quantity,risk_valuation_usdt,"
            "risk_valuation_at,state,client_order_id,venue_order_id,"
            "consumed_fill_evidence,expires_at) VALUES("
            "%s,%s,%s,%s,'S3','conflict-sell','BTCUSDT.BINANCE','BOTH','SPOT_SELL',"
            "'SELL','BTC',1,1,0,1,10,clock_timestamp(),'FILLED',"
            "'conflict-sell-client','8502',"
            "jsonb_build_array(jsonb_build_object('order_event_id',%s,"
            "'venue_fill_id','conflict-sell-fill','filled_quantity','1',"
            "'consumed_requirement','1')),clock_timestamp()+interval '5 minutes')",
            (buy_claim_id, pool_id, epoch_id, pool_key, sell_fill_id),
        )
        cursor.execute(
            "INSERT INTO strategy_inventory_lots("
            "pool_id,epoch_id,strategy_id,instrument_id,asset,base_quantity,cost_amount,"
            "cost_currency,remaining_base_quantity,remaining_cost_amount,"
            "consumed_cost_amount,fee_amount,client_order_id,venue_order_id,trade_id,"
            "order_event_id,supersedes_lot_id,lot_state,acquired_at) VALUES("
            "%s,%s,'S3','BTCUSDT.BINANCE','BTC',1,10,'USDT',0,0,10,0,"
            "'conflict-sell-client','8502',%s,%s,%s,'CLOSED',clock_timestamp())",
            (
                pool_id, epoch_id, f"conflict-sell-trade:{root_lot_id}",
                sell_fill_id, root_lot_id,
            ),
        )
        cursor.execute("SET ROLE accounting_coordinator")
        with pytest.raises(Exception, match="exceeds committed occupancy"):
            cursor.execute(
                "SELECT public.release_spot_buy_commitments_from_reduction(%s,%s,%s)",
                (pool_id, epoch_id, sell_fill_id),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT committed_quantity,jsonb_array_length(consumed_fill_evidence) "
            "FROM capital_reservations WHERE reservation_id=%s", (buy_id,),
        )
        assert cursor.fetchone() == (Decimal("1"), 1)


def test_live_concurrent_spot_sell_reservations_cannot_cumulatively_oversell(
    accounting_journal_pg,  # noqa: F811
):
    name, connection = accounting_journal_pg
    psycopg2 = pytest.importorskip("psycopg2")
    pool_key = f"spot-race-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key, kind="SPOT")
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "spot-race", wallet=None,
            spot_free="500", spot_locked="0", fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute(
            "INSERT INTO strategy_inventory_lots("
            "pool_id,epoch_id,strategy_id,instrument_id,asset,base_quantity,"
            "cost_amount,cost_currency,remaining_base_quantity,fee_amount,"
            "client_order_id,venue_order_id,trade_id,lot_state,acquired_at) VALUES("
            "%s,%s,'S3','BTCUSDT.BINANCE','BTC',1,10,'USDT',1,0,"
            "'owned-client','owned-venue','owned-trade','OPEN',clock_timestamp())",
            (pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        for suffix in ("a", "b"):
            _entry_intent(
                cursor, pool_key, f"spot-race-{suffix}", f"spot-race-client-{suffix}",
                "BTCUSDT.BINANCE", side="SELL", position_side="BOTH",
                quantity="0.6", notional="6", leverage=None,
            )
        cursor.execute("RESET ROLE")
    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )

    def reserve(suffix: str):
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = True
        try:
            with worker.cursor() as cursor:
                cursor.execute("SET ROLE strategy_user")
                cursor.execute(
                    "SELECT public.reserve_strategy_capital("
                    "%s,'S3',%s,'BTCUSDT.BINANCE','BOTH','SPOT_SELL','SELL',"
                    "clock_timestamp()+interval '5 minutes')",
                    (pool_key, f"spot-race-{suffix}"),
                )
                return cursor.fetchone()[0]
        finally:
            worker.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(reserve, ("a", "b")))
    assert sum(result["eligible"] is True for result in results) == 1
    blocked = next(result for result in results if result["eligible"] is False)
    assert "oversell" in blocked["block_reason"]


def test_live_reservation_oversubscription_and_lease_fencing_fail_closed(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"reserve-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "reserve", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "request-1", "client-1",
            "BTCUSDT-PERP.BINANCE", notional="800", leverage="10",
        )
        call = (
            "SELECT public.reserve_strategy_capital("
            "%s,'S3',%s,'BTCUSDT-PERP.BINANCE','LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')"
        )
        cursor.execute(call, (pool_key, "request-1"))
        first = cursor.fetchone()[0]
        assert first["eligible"] is True
        assert Decimal(first["max_deployable"]) == Decimal("100")
        _entry_intent(
            cursor, pool_key, "request-2", "client-2",
            "BTCUSDT-PERP.BINANCE", notional="300", leverage="10",
        )
        cursor.execute(call, (pool_key, "request-2"))
        blocked = cursor.fetchone()[0]
        assert blocked["eligible"] is False
        assert "unproven" in blocked["block_reason"]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,'client-1')",
            (first["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "SUBMITTING"
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted("
            "%s,'client-1','venue-1')",
            (first["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "SUBMITTED"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT-PERP.BINANCE','client-1',"
            "'venue-1',0.375,1700000000000000000,1700000000000000001,%s,%s,"
            "'LONG','fill-1')",
            (pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'venue-1','fill-1',30,clock_timestamp())",
            (first["reservation_id"],),
        )
        partial = cursor.fetchone()[0]
        assert partial["state"] == "PARTIALLY_FILLED"
        assert Decimal(partial["held_quantity"]) == Decimal("50")
        assert Decimal(partial["committed_quantity"]) == Decimal("30")
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side,venue_fill_id) VALUES("
            "'FILLED','TRADER','S3','BTCUSDT-PERP.BINANCE','client-1',"
            "'venue-1',0.125,1700000000000000002,1700000000000000003,%s,%s,"
            "'LONG','fill-2')",
            (pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'venue-1','fill-2',0.001,clock_timestamp())",
            (first["reservation_id"],),
        )
        second_fill = cursor.fetchone()[0]
        assert Decimal(second_fill["held_quantity"]) == Decimal("40")
        assert Decimal(second_fill["committed_quantity"]) == Decimal("40")
        cursor.execute(
            "SELECT public.consume_strategy_reservation("
            "%s,'venue-1','fill-1',999,clock_timestamp())",
            (first["reservation_id"],),
        )
        replay_a = cursor.fetchone()[0]
        assert replay_a["replayed"] is True
        assert Decimal(replay_a["held_quantity"]) == Decimal("40")
        assert Decimal(replay_a["committed_quantity"]) == Decimal("40")
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,quantity,ts_event,ts_init,pool_id,epoch_id,position_side) "
            "VALUES('UPDATED','TRADER','S3','BTCUSDT-PERP.BINANCE','client-1',"
            "'venue-1',0.875,1700000000000000004,1700000000000000005,%s,%s,'LONG')",
            (pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.amend_strategy_reservation("
            "%s,999,0,NULL)", (first["reservation_id"],),
        )
        amended = cursor.fetchone()[0]
        assert Decimal(amended["held_quantity"]) == Decimal("30")
        with pytest.raises(Exception, match="claim release is not proven safe"):
            cursor.execute(
                "SELECT public.begin_strategy_instrument_claim_release(%s)",
                (first["reservation_id"],),
            )
        with pytest.raises(Exception, match="permission denied"):
            cursor.execute(
                "SELECT public.finalize_strategy_instrument_claim_release("
                "%s,clock_timestamp(),'caller timestamp is not proof')",
                (first["reservation_id"],),
            )
        _entry_intent(
            cursor, pool_key, "request-unknown", "client-unknown",
            "ETHUSDT-PERP.BINANCE", notional="200", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','request-unknown','ETHUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        unknown = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE capital_reservations SET expires_at=clock_timestamp()-interval '1 second' "
            "WHERE reservation_id=%s", (unknown["reservation_id"],),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.expire_strategy_reservations(%s)", (pool_key,),
        )
        assert cursor.fetchone()[0] == 1
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,held_quantity,block_reason FROM capital_reservations "
            "WHERE reservation_id=%s", (unknown["reservation_id"],),
        )
        state, held, reason = cursor.fetchone()
        assert state == "EXPIRED_BLOCKED"
        assert held == Decimal("20")
        assert "unknown submission outcome" in reason
        s4_claim_id = str(uuid.uuid4())
        cursor.execute("BEGIN")
        cursor.execute(
            "INSERT INTO capital_reservations("
            "claim_id,pool_id,epoch_id,pool_key,strategy_id,request_id,instrument_id,"
            "position_side,order_class,side,reservation_asset,requested_quantity,"
            "approved_quantity,held_quantity,committed_quantity,risk_valuation_usdt,"
            "risk_valuation_at,state,expires_at) VALUES("
            "%s,%s,%s,%s,'S4','s4-bootstrap','SOLUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY','USDT',10,10,10,0,10,clock_timestamp(),"
            "'HELD',clock_timestamp()+interval '5 minutes') RETURNING reservation_id",
            (s4_claim_id, pool_id, epoch_id, pool_key),
        )
        s4_reservation = cursor.fetchone()[0]
        cursor.execute(
            "INSERT INTO strategy_instrument_claims("
            "claim_id,strategy_id,instrument_id,account_type,venue,source,active,updated_at,"
            "note,request_id,pool_key,epoch_id,position_side,venue_position_id,"
            "reservation_id,lifecycle_state,created_at) VALUES("
            "%s,'S4','SOLUSDT-PERP.BINANCE','futures','BINANCE','test',true,"
            "clock_timestamp(),'isolation','s4-bootstrap',%s,%s,'LONG',"
            "'SOLUSDT-PERP.BINANCE-LONG',%s,'PROVISIONAL',clock_timestamp())",
            (s4_claim_id, pool_key, epoch_id, s4_reservation),
        )
        cursor.execute("COMMIT")
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT pool_id,strategy_id,reservation_id,"
            "claim_lifecycle_state,reservation_state "
            "FROM public.read_strategy_reservation_bootstrap(%s,'S3')",
            (pool_key,),
        )
        bootstrap = cursor.fetchall()
        assert bootstrap == [
            (pool_id, "S3", first["reservation_id"], "ACTIVE", "PARTIALLY_FILLED"),
            (
                pool_id,
                "S3",
                unknown["reservation_id"],
                "RECOVERY_REQUIRED",
                "EXPIRED_BLOCKED",
            ),
        ]
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE accounting_manager")
        with pytest.raises(Exception, match="terminal venue order evidence is missing"):
            cursor.execute(
                "SELECT public.recover_orphaned_capital_reservation("
                "%s,%s,'manager-test','no proof')",
                (pool_id, unknown["reservation_id"]),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "ts_event,ts_init,pool_id,epoch_id,position_side) VALUES("
            "'REJECTED','TRADER','S3','ETHUSDT-PERP.BINANCE','client-unknown',"
            "1700000000000000006,1700000000000000007,%s,%s,'LONG')",
            (pool_id, epoch_id),
        )
        unknown_recovery_at = datetime.now(timezone.utc).isoformat()
        unknown_recovery_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "unknown-recovery-flat", wallet="500",
            fetched_at=unknown_recovery_at,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "ETHUSDT", "positionSide": "LONG",
                    "positionAmt": "0",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, unknown_recovery_snapshot,
            expected="500", observed="500",
            source_fresh_at=unknown_recovery_at,
        )
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.recover_orphaned_capital_reservation("
            "%s,%s,'manager-test','persisted reject')",
            (pool_id, unknown["reservation_id"]),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="permission denied"):
            cursor.execute("SELECT * FROM capital_reservations")
        _entry_intent(
            cursor, pool_key, "lease-request", "lease-client",
            "ADAUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','lease-request','ADAUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        lease_reservation = cursor.fetchone()[0]
        with pytest.raises(Exception, match="reservation is missing"):
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,'ADAUSDT-PERP.BINANCE','S3','runner-a',"
                "clock_timestamp()+interval '4 minutes')",
                (str(uuid.uuid4()), pool_key),
            )
        with pytest.raises(Exception, match="exact held reservation and claim"):
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,'ADAUSDT-PERP.BINANCE','S4','runner-a',"
                "clock_timestamp()+interval '4 minutes')",
                (lease_reservation["reservation_id"], pool_key),
            )
        for invalid_expiry in (
            "'infinity'::timestamptz",
            "clock_timestamp()-interval '1 second'",
            "clock_timestamp()+interval '1 day'",
        ):
            with pytest.raises(Exception, match="finite future bounded expiry"):
                cursor.execute(
                    "SELECT public.authorize_symbol_risk_configuration("
                    "%s,%s,'ADAUSDT-PERP.BINANCE','S3','runner-a',"
                    f"{invalid_expiry})",
                    (lease_reservation["reservation_id"], pool_key),
                )
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'ADAUSDT-PERP.BINANCE','S3','runner-a',"
            "clock_timestamp()+interval '4 minutes')",
            (lease_reservation["reservation_id"], pool_key),
        )
        lease = cursor.fetchone()[0]
        assert lease["fencing_generation"] == 1
        cursor.execute(
            "SELECT lease_id,lease_fencing_generation FROM "
            "public.read_strategy_reservation_bootstrap(%s,'S3') "
            "WHERE reservation_id=%s",
            (pool_key, lease_reservation["reservation_id"]),
        )
        assert cursor.fetchone() == (
            str(lease["lease_id"]), lease["fencing_generation"],
        )
        denied_generation = _validate_symbol_mutation(
            cursor, lease["lease_id"], 2, "runner-a", "ADAUSDT-PERP.BINANCE",
        )
        assert denied_generation["authorized"] is False
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE symbol_risk_configuration_leases "
            "SET expires_at=clock_timestamp()-interval '1 second' WHERE lease_id=%s",
            (lease["lease_id"],),
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="permission denied"):
            cursor.execute(
                "SELECT public.expire_symbol_risk_configuration_leases(%s)",
                (pool_key,),
            )
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE accounting_coordinator")
        cursor.execute(
            "SELECT public.expire_symbol_risk_configuration_leases(%s)",
            (pool_key,),
        )
        assert cursor.fetchone()[0] == 1
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE capital_reservations SET state='SUBMITTED',"
            "client_order_id='lease-uncertain-client' WHERE reservation_id=%s",
            (lease_reservation["reservation_id"],),
        )
        cursor.execute("SET ROLE accounting_manager")
        with pytest.raises(Exception, match="lacks fenced signed readback"):
            cursor.execute(
                "SELECT public.recover_symbol_risk_configuration("
                "%s,1,clock_timestamp(),'unsafe submitted recovery')",
                (lease["lease_id"],),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE capital_reservations SET state='HELD',"
            "client_order_id='lease-client' WHERE reservation_id=%s",
            (lease_reservation["reservation_id"],),
        )
        recovery_at = datetime.now(timezone.utc)
        recovery_text = recovery_at.isoformat()
        recovery_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-recovery", wallet="500",
            fetched_at=recovery_text,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "ADAUSDT", "position_side": "LONG", "quantity": "0",
                    "leverage": "10", "margin_mode": "ISOLATED",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, recovery_snapshot, expected="500", observed="500",
            source_fresh_at=recovery_text,
        )
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.recover_symbol_risk_configuration("
            "%s,1,%s,'signed leverage readback')",
            (lease["lease_id"], recovery_at),
        )
        recovered = cursor.fetchone()[0]
        assert recovered["state"] == "RELEASED"
        assert recovered["replayed"] is False
        cursor.execute(
            "SELECT public.recover_symbol_risk_configuration("
            "%s,1,%s,'signed leverage readback')",
            (lease["lease_id"], recovery_at),
        )
        assert cursor.fetchone()[0]["replayed"] is True
        with pytest.raises(Exception, match="replay conflicts"):
            cursor.execute(
                "SELECT public.recover_symbol_risk_configuration("
                "%s,1,%s,'conflicting readback')",
                (lease["lease_id"], recovery_at + timedelta(milliseconds=1)),
            )
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'ADAUSDT-PERP.BINANCE','S3','runner-b',"
            "clock_timestamp()+interval '4 minutes')",
            (lease_reservation["reservation_id"], pool_key),
        )
        restarted = cursor.fetchone()[0]
        assert restarted["fencing_generation"] == 2
        assert _validate_symbol_mutation(
            cursor, restarted["lease_id"], 2, "runner-b", "ADAUSDT-PERP.BINANCE",
        )["state"] == "MUTATING"
        cursor.execute("RESET ROLE")
        release_at = datetime.now(timezone.utc)
        release_text = release_at.isoformat()
        release_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-restart-release", wallet="500",
            fetched_at=release_text,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "ADAUSDT", "position_side": "LONG", "quantity": "0",
                    "leverage": "10", "margin_mode": "ISOLATED",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, release_snapshot, expected="500", observed="500",
            source_fresh_at=release_text,
        )
        cursor.execute("SET ROLE accounting_coordinator")
        cursor.execute(
            "SELECT public.release_symbol_risk_configuration(%s,2,%s)",
            (restarted["lease_id"], release_at),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT reservation_id,lifecycle_state,position_side FROM "
            "strategy_instrument_claims WHERE reservation_id=%s",
            (first["reservation_id"],),
        )
        assert cursor.fetchone() == (first["reservation_id"], "ACTIVE", "LONG")


@pytest.mark.parametrize(
    "expiry_sql",
    ("'infinity'::timestamptz", "clock_timestamp()-interval '1 second'",
     "clock_timestamp()+interval '1 day'"),
)
def test_live_reservation_expiry_must_be_finite_future_and_bounded(
    accounting_journal_pg, expiry_sql,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"bounded-expiry-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "bounded-expiry", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "bounded-expiry", "bounded-expiry-client",
            "BTCUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        with pytest.raises(Exception, match="finite future bounded expiry"):
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3','bounded-expiry','BTCUSDT-PERP.BINANCE','LONG',"
                f"'ENTRY_INCREASE','BUY',{expiry_sql})",
                (pool_key,),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*) FROM capital_reservations WHERE request_id='bounded-expiry'",
        )
        assert cursor.fetchone()[0] == 0


def test_live_proven_unsubmitted_local_denial_releases_only_exact_no_route(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"local-denial-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor,
            pool_id,
            epoch_id,
            "local-denial",
            wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor,
            epoch_id,
            snapshot_id,
            expected="500",
            observed="500",
            source_fresh_at=fresh_at,
        )

        cursor.execute("SET ROLE strategy_user")
        reservations = {}
        for label, instrument in (
            ("exact", "SOLUSDT-PERP.BINANCE"),
            ("routed", "ADAUSDT-PERP.BINANCE"),
            ("shared-origin", "XRPUSDT-PERP.BINANCE"),
            ("shared-reuse", "XRPUSDT-PERP.BINANCE"),
        ):
            client_order_id = f"local-denial-{label}-client"
            _entry_intent(
                cursor,
                pool_key,
                f"local-denial-{label}",
                client_order_id,
                instrument,
                position_side="LONG",
                notional="10",
                leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, f"local-denial-{label}", instrument),
            )
            reservations[label] = cursor.fetchone()[0] | {
                "client_order_id": client_order_id,
                "instrument_id": instrument,
            }
            cursor.execute(
                "SELECT public.activate_strategy_instrument_claim(%s,%s)",
                (reservations[label]["reservation_id"], client_order_id),
            )
            assert cursor.fetchone()[0]["state"] == "SUBMITTING"
        cursor.execute("RESET ROLE")

        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,reconciliation,ts_event,ts_init,pool_id,epoch_id,"
            "position_side) VALUES("
            "'DENIED','TRADER','S3',%s,%s,NULL,false,"
            "1700000000000000900,1700000000000000901,%s,%s,'LONG') RETURNING id",
            (
                reservations["exact"]["instrument_id"],
                reservations["exact"]["client_order_id"],
                pool_id,
                epoch_id,
            ),
        )
        proof_id = cursor.fetchone()[0]
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
            (reservations["exact"]["reservation_id"],),
        )
        released = cursor.fetchone()[0]
        assert released == {
            "reservation_id": reservations["exact"]["reservation_id"],
            "state": "RELEASED",
            "claim_id": reservations["exact"]["claim_id"],
            "claim_state": "RELEASED",
            "proof_order_event_id": proof_id,
            "replayed": False,
        }
        cursor.execute(
            "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
            (reservations["exact"]["reservation_id"],),
        )
        replayed = cursor.fetchone()[0]
        assert replayed["proof_order_event_id"] == proof_id
        assert replayed["replayed"] is True

        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,reconciliation,ts_event,ts_init,pool_id,epoch_id,"
            "position_side) VALUES("
            "'SUBMITTED','TRADER','S3',%s,%s,'late-impossible-route',false,"
            "1700000000000000904,1700000000000000905,%s,%s,'LONG')",
            (
                reservations["exact"]["instrument_id"],
                reservations["exact"]["client_order_id"],
                pool_id,
                epoch_id,
            ),
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="exact no-route proof"):
            cursor.execute(
                "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
                (reservations["exact"]["reservation_id"],),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,reconciliation,ts_event,ts_init,pool_id,epoch_id,"
            "position_side) VALUES("
            "'DENIED','TRADER','S3',%s,%s,NULL,false,"
            "1700000000000000902,1700000000000000903,%s,%s,'LONG') RETURNING id",
            (
                reservations["shared-reuse"]["instrument_id"],
                reservations["shared-reuse"]["client_order_id"],
                pool_id,
                epoch_id,
            ),
        )
        shared_proof_id = cursor.fetchone()[0]
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
            (reservations["shared-reuse"]["reservation_id"],),
        )
        shared_released = cursor.fetchone()[0]
        assert shared_released["state"] == "RELEASED"
        assert shared_released["claim_id"] == reservations["shared-origin"]["claim_id"]
        assert shared_released["claim_state"] == "ACTIVE"
        assert shared_released["proof_order_event_id"] == shared_proof_id
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT lifecycle_state,active FROM strategy_instrument_claims "
            "WHERE claim_id=%s",
            (reservations["shared-origin"]["claim_id"],),
        )
        assert cursor.fetchone() == ("ACTIVE", True)
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="permission denied"):
            cursor.execute(
                "SELECT public.release_strategy_reservation("
                "%s,clock_timestamp(),'forbidden generic release')",
                (reservations["routed"]["reservation_id"],),
            )
        cursor.execute("RESET ROLE")

        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,reconciliation,ts_event,ts_init,pool_id,epoch_id,"
            "position_side) VALUES("
            "'SUBMITTED','TRADER','S3',%s,%s,'venue-routed',false,"
            "1700000000000000910,1700000000000000911,%s,%s,'LONG'),("
            "'DENIED','TRADER','S3',%s,%s,NULL,false,"
            "1700000000000000912,1700000000000000913,%s,%s,'LONG')",
            (
                reservations["routed"]["instrument_id"],
                reservations["routed"]["client_order_id"],
                pool_id,
                epoch_id,
                reservations["routed"]["instrument_id"],
                reservations["routed"]["client_order_id"],
                pool_id,
                epoch_id,
            ),
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="exact no-route proof"):
            cursor.execute(
                "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
                (reservations["routed"]["reservation_id"],),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,held_quantity,committed_quantity FROM capital_reservations "
            "WHERE reservation_id=%s",
            (reservations["routed"]["reservation_id"],),
        )
        assert cursor.fetchone() == ("SUBMITTING", Decimal("1"), Decimal("0"))


def test_live_lifecycle_writer_rejects_noncanonical_denial_identity_and_provenance(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"denial-closure-{uuid.uuid4().hex[:8]}"
    native_strategy_id = "MacheteV8b_NT-S3"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "denial-closure", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        reservations = {}
        for label in (
            "short-alias", "lower-alias", "padded-alias", "null-recon",
            "true-recon", "padded-denial", "lower-route", "padded-route",
        ):
            client_order_id = f"denial-closure-{label}-client"
            instrument = f"{label.replace('-', '').upper()}USDT-PERP.BINANCE"
            reservations[label] = _submitting_reservation(
                cursor, pool_key, f"denial-closure-{label}", client_order_id,
                instrument, trader_id=native_strategy_id,
            ) | {
                "client_order_id": client_order_id,
                "instrument_id": instrument,
            }

        base_payload = {
            "event_type": "DENIED",
            "trader_id": "TRADER",
            "strategy_id": native_strategy_id,
            "reconciliation": False,
            "ts_event": 1700000000000010000,
            "ts_init": 1700000000000010001,
        }
        for label, strategy_alias in (
            ("short-alias", "S3"),
            ("lower-alias", native_strategy_id.lower()),
            ("padded-alias", f" {native_strategy_id} "),
        ):
            reservation = reservations[label]
            payload = base_payload | {
                "strategy_id": strategy_alias,
                "instrument_id": reservation["instrument_id"],
                "client_order_id": reservation["client_order_id"],
            }
            with pytest.raises(Exception, match="identity is contradictory"):
                _record_reservation_lifecycle_event(
                    cursor, reservation["reservation_id"], payload,
                )

        for label, reconciliation in (("null-recon", None), ("true-recon", True)):
            reservation = reservations[label]
            payload = base_payload | {
                "reconciliation": reconciliation,
                "instrument_id": reservation["instrument_id"],
                "client_order_id": reservation["client_order_id"],
            }
            with pytest.raises(Exception, match="DENIED lifecycle evidence is not exact"):
                _record_reservation_lifecycle_event(
                    cursor, reservation["reservation_id"], payload,
                )
        cursor.execute("RESET ROLE")

        padded = reservations["padded-denial"]
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,reconciliation,ts_event,ts_init,pool_id,epoch_id,"
            "position_side) VALUES("
            "'DENIED','TRADER',%s,%s,%s,NULL,false,"
            "1700000000000010010,1700000000000010011,%s,%s,'LONG')",
            (
                f" {native_strategy_id} ", padded["instrument_id"],
                padded["client_order_id"], pool_id, epoch_id,
            ),
        )

        for label, route_strategy in (
            ("lower-route", native_strategy_id.lower()),
            ("padded-route", f" {native_strategy_id} "),
        ):
            reservation = reservations[label]
            cursor.execute(
                "INSERT INTO order_events("
                "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_order_id,reconciliation,ts_event,ts_init,pool_id,epoch_id,"
                "position_side) VALUES("
                "'DENIED','TRADER',%s,%s,%s,NULL,false,"
                "1700000000000010020,1700000000000010021,%s,%s,'LONG'),("
                "'SUBMITTED','TRADER',%s,%s,%s,'venue-route',false,"
                "1700000000000010022,1700000000000010023,%s,%s,'LONG')",
                (
                    native_strategy_id, reservation["instrument_id"],
                    reservation["client_order_id"], pool_id, epoch_id,
                    route_strategy, reservation["instrument_id"],
                    reservation["client_order_id"], pool_id, epoch_id,
                ),
            )

        cursor.execute("SET ROLE strategy_user")
        for label in ("padded-denial", "lower-route", "padded-route"):
            with pytest.raises(Exception, match="exact no-route proof"):
                cursor.execute(
                    "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
                    (reservations[label]["reservation_id"],),
                )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT request_id,state,held_quantity,committed_quantity "
            "FROM capital_reservations WHERE pool_id=%s ORDER BY request_id",
            (pool_id,),
        )
        rows = cursor.fetchall()
        assert len(rows) == len(reservations)
        assert all(row[1:] == ("SUBMITTING", Decimal("1"), Decimal("0")) for row in rows)


def test_live_direct_strategy_lifecycle_insert_requires_protected_writer(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"direct-lifecycle-{uuid.uuid4().hex[:8]}"
    instrument = "LINKUSDT-PERP.BINANCE"
    native_strategy_id = "MacheteV8b_NT-S3"
    client_order_id = "direct-lifecycle-client"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "direct-lifecycle", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        reservation = _submitting_reservation(
            cursor, pool_key, "direct-lifecycle", client_order_id, instrument,
            trader_id=native_strategy_id,
        )
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "reconciliation,ts_event,ts_init) VALUES("
            "'DENIED','TRADER',%s,%s,'unrelated-client',false,"
            "1700000000000010000,1700000000000010001)",
            (native_strategy_id, instrument),
        )
        with pytest.raises(
            Exception,
            match="protected reservation lifecycle writer is required",
        ):
            cursor.execute(
                "INSERT INTO order_events("
                "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "reconciliation,ts_event,ts_init) VALUES("
                "'DENIED','TRADER',%s,%s,%s,false,"
                "1700000000000010002,1700000000000010003)",
                (native_strategy_id, instrument, client_order_id),
            )
        denial_id = _record_reservation_lifecycle_event(
            cursor, reservation["reservation_id"], {
                "event_type": "DENIED", "trader_id": "TRADER",
                "strategy_id": native_strategy_id, "instrument_id": instrument,
                "client_order_id": client_order_id, "reconciliation": False,
                "ts_event": 1700000000000010004,
                "ts_init": 1700000000000010005,
            },
        )
        assert denial_id > 0
        cursor.execute("RESET ROLE")


def test_live_released_reservation_rejects_late_direct_route_evidence(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"released-direct-route-{uuid.uuid4().hex[:8]}"
    instrument = "ATOMUSDT-PERP.BINANCE"
    native_strategy_id = "MacheteV8b_NT-S3"
    client_order_id = "released-direct-route-client"
    unrelated_instrument = "UNIUSDT-PERP.BINANCE"
    unrelated_client_order_id = "unrelated-direct-route-client"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "released-direct-route", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        reservation = _submitting_reservation(
            cursor, pool_key, "released-direct-route", client_order_id, instrument,
            trader_id=native_strategy_id,
        )
        denial_id = _record_reservation_lifecycle_event(
            cursor, reservation["reservation_id"], {
                "event_type": "DENIED", "trader_id": "TRADER",
                "strategy_id": native_strategy_id, "instrument_id": instrument,
                "client_order_id": client_order_id, "reconciliation": False,
                "ts_event": 1700000000000010030,
                "ts_init": 1700000000000010031,
            },
        )
        assert denial_id > 0
        cursor.execute(
            "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
            (reservation["reservation_id"],),
        )
        released = cursor.fetchone()[0]
        assert released["state"] == "RELEASED"
        assert released["reservation_id"] == reservation["reservation_id"]
        assert released["proof_order_event_id"] == denial_id
        with pytest.raises(
            Exception,
            match="protected reservation lifecycle writer is required",
        ):
            cursor.execute(
                "INSERT INTO order_events("
                "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_order_id,reconciliation,ts_event,ts_init) VALUES("
                "'SUBMITTED','TRADER',%s,%s,%s,'late-direct-route',false,"
                "1700000000000010032,1700000000000010033)",
                (native_strategy_id, instrument, client_order_id),
            )
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,reconciliation,ts_event,ts_init) VALUES("
            "'SUBMITTED','TRADER',%s,%s,%s,'unrelated-direct-route',false,"
            "1700000000000010034,1700000000000010035)",
            (
                native_strategy_id, unrelated_instrument,
                unrelated_client_order_id,
            ),
        )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,held_quantity,committed_quantity "
            "FROM capital_reservations WHERE reservation_id=%s",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == ("RELEASED", Decimal("0"), Decimal("0"))
        cursor.execute(
            "SELECT count(*) FROM order_events WHERE instrument_id=%s "
            "AND client_order_id=%s AND venue_order_id='late-direct-route'",
            (instrument, client_order_id),
        )
        assert cursor.fetchone() == (0,)
        cursor.execute(
            "SELECT count(*) FROM order_events WHERE instrument_id=%s "
            "AND client_order_id=%s AND venue_order_id='unrelated-direct-route'",
            (unrelated_instrument, unrelated_client_order_id),
        )
        assert cursor.fetchone() == (1,)


def test_live_local_denial_cleanup_rejects_mismatched_intent_client(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"denial-intent-client-{uuid.uuid4().hex[:8]}"
    instrument = "NEARUSDT-PERP.BINANCE"
    native_strategy_id = "MacheteV8b_NT-S3"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "denial-intent-client", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "denial-intent-client", "intent-client", instrument,
            trader_id=native_strategy_id, notional="10", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','denial-intent-client',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,'different-client')",
            (reservation["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "SUBMITTING"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "reconciliation,ts_event,ts_init,pool_id,epoch_id,position_side) VALUES("
            "'DENIED','TRADER',%s,%s,'different-client',false,"
            "1700000000000010030,1700000000000010031,%s,%s,'LONG')",
            (native_strategy_id, instrument, pool_id, epoch_id),
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="immutable intent identity"):
            cursor.execute(
                "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
                (reservation["reservation_id"],),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,held_quantity,committed_quantity FROM capital_reservations "
            "WHERE reservation_id=%s", (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == ("SUBMITTING", Decimal("1"), Decimal("0"))


def test_live_lifecycle_route_writer_first_serializes_before_denial_cleanup(
    accounting_journal_pg,  # noqa: F811
):
    psycopg2 = pytest.importorskip("psycopg2")
    name, connection = accounting_journal_pg
    pool_key = f"route-writer-first-{uuid.uuid4().hex[:8]}"
    instrument = "ATOMUSDT-PERP.BINANCE"
    native_strategy_id = "MacheteV8b_NT-S3"
    client_order_id = "route-writer-first-client"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "route-writer-first", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        reservation = _submitting_reservation(
            cursor, pool_key, "route-writer-first", client_order_id, instrument,
            trader_id=native_strategy_id,
        )
        _record_reservation_lifecycle_event(
            cursor, reservation["reservation_id"], {
                "event_type": "DENIED", "trader_id": "TRADER",
                "strategy_id": native_strategy_id, "instrument_id": instrument,
                "client_order_id": client_order_id, "reconciliation": False,
                "ts_event": 1700000000000010100,
                "ts_init": 1700000000000010101,
            },
        )
        cursor.execute("RESET ROLE")

    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )
    route_inserted = Event()
    allow_route_commit = Event()
    cleanup_attempted = Event()
    cleanup_pid = {}

    def write_route_then_commit():
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = False
        try:
            with worker.cursor() as cursor:
                cursor.execute("SET ROLE strategy_user")
                event_id = _record_reservation_lifecycle_event(
                    cursor, reservation["reservation_id"], {
                        "event_type": "SUBMITTED", "trader_id": "TRADER",
                        "strategy_id": native_strategy_id,
                        "instrument_id": instrument,
                        "client_order_id": client_order_id,
                        "venue_order_id": "writer-first-venue",
                        "reconciliation": False,
                        "ts_event": 1700000000000010102,
                        "ts_init": 1700000000000010103,
                    },
                )
                route_inserted.set()
                assert allow_route_commit.wait(timeout=10)
            worker.commit()
            return event_id
        finally:
            worker.close()

    def cleanup_after_route():
        assert route_inserted.wait(timeout=10)
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = True
        try:
            with worker.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                cleanup_pid["value"] = cursor.fetchone()[0]
                cursor.execute("SET ROLE strategy_user")
                cleanup_attempted.set()
                try:
                    cursor.execute(
                        "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
                        (reservation["reservation_id"],),
                    )
                    return ("released", cursor.fetchone()[0])
                except Exception as exc:
                    return ("denied", str(exc))
        finally:
            worker.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        route_future = executor.submit(write_route_then_commit)
        assert route_inserted.wait(timeout=10)
        cleanup_future = executor.submit(cleanup_after_route)
        assert cleanup_attempted.wait(timeout=10)
        deadline = time.monotonic() + 5
        waiting = False
        while time.monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s",
                    (cleanup_pid["value"],),
                )
                row = cursor.fetchone()
            if row and row[0] == "Lock":
                waiting = True
                break
            time.sleep(0.02)
        assert waiting is True
        allow_route_commit.set()
        route_event_id = route_future.result(timeout=10)
        cleanup_status, cleanup_result = cleanup_future.result(timeout=10)
    assert route_event_id > 0
    assert cleanup_status == "denied"
    assert "exact no-route proof" in cleanup_result
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT state,held_quantity,committed_quantity FROM capital_reservations "
            "WHERE reservation_id=%s", (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == ("SUBMITTING", Decimal("1"), Decimal("0"))
        cursor.execute(
            "SELECT count(*) FROM order_events WHERE instrument_id=%s "
            "AND client_order_id=%s AND venue_order_id='writer-first-venue'",
            (instrument, client_order_id),
        )
        assert cursor.fetchone() == (1,)


def test_live_denial_cleanup_first_blocks_late_route_phantom_insert(
    accounting_journal_pg,  # noqa: F811
):
    psycopg2 = pytest.importorskip("psycopg2")
    name, connection = accounting_journal_pg
    pool_key = f"cleanup-first-{uuid.uuid4().hex[:8]}"
    instrument = "ALGOUSDT-PERP.BINANCE"
    native_strategy_id = "MacheteV8b_NT-S3"
    client_order_id = "cleanup-first-client"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "cleanup-first", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        reservation = _submitting_reservation(
            cursor, pool_key, "cleanup-first", client_order_id, instrument,
            trader_id=native_strategy_id,
        )
        denial_id = _record_reservation_lifecycle_event(
            cursor, reservation["reservation_id"], {
                "event_type": "DENIED", "trader_id": "TRADER",
                "strategy_id": native_strategy_id, "instrument_id": instrument,
                "client_order_id": client_order_id, "reconciliation": False,
                "ts_event": 1700000000000010110,
                "ts_init": 1700000000000010111,
            },
        )
        cursor.execute("RESET ROLE")

    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )
    cleanup_finished = Event()
    allow_cleanup_commit = Event()
    route_attempted = Event()
    route_pid = {}

    def cleanup_then_commit():
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = False
        try:
            with worker.cursor() as cursor:
                cursor.execute("SET ROLE strategy_user")
                cursor.execute(
                    "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
                    (reservation["reservation_id"],),
                )
                released = cursor.fetchone()[0]
                cleanup_finished.set()
                assert allow_cleanup_commit.wait(timeout=10)
            worker.commit()
            return released
        finally:
            worker.close()

    def write_route_after_cleanup():
        assert cleanup_finished.wait(timeout=10)
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = True
        try:
            with worker.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                route_pid["value"] = cursor.fetchone()[0]
                cursor.execute("SET ROLE strategy_user")
                route_attempted.set()
                try:
                    event_id = _record_reservation_lifecycle_event(
                        cursor, reservation["reservation_id"], {
                            "event_type": "SUBMITTED", "trader_id": "TRADER",
                            "strategy_id": native_strategy_id,
                            "instrument_id": instrument,
                            "client_order_id": client_order_id,
                            "venue_order_id": "cleanup-first-late-venue",
                            "reconciliation": False,
                            "ts_event": 1700000000000010112,
                            "ts_init": 1700000000000010113,
                        },
                    )
                    return ("inserted", event_id)
                except Exception as exc:
                    return ("denied", str(exc))
        finally:
            worker.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        cleanup_future = executor.submit(cleanup_then_commit)
        assert cleanup_finished.wait(timeout=10)
        route_future = executor.submit(write_route_after_cleanup)
        assert route_attempted.wait(timeout=10)
        deadline = time.monotonic() + 5
        waiting = False
        while time.monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s",
                    (route_pid["value"],),
                )
                row = cursor.fetchone()
            if row and row[0] == "Lock":
                waiting = True
                break
            time.sleep(0.02)
        assert waiting is True
        allow_cleanup_commit.set()
        released = cleanup_future.result(timeout=10)
        route_status, route_result = route_future.result(timeout=10)
    assert released["state"] == "RELEASED"
    assert released["proof_order_event_id"] == denial_id
    assert route_status == "denied"
    assert "released reservation cannot accept lifecycle evidence" in route_result
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT state,held_quantity,committed_quantity FROM capital_reservations "
            "WHERE reservation_id=%s", (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == ("RELEASED", Decimal("0"), Decimal("0"))
        cursor.execute(
            "SELECT count(*) FROM order_events WHERE instrument_id=%s "
            "AND client_order_id=%s AND venue_order_id IS NOT NULL",
            (instrument, client_order_id),
        )
        assert cursor.fetchone() == (0,)


def test_live_proven_unsubmitted_release_accepts_exact_bridge_denial_identity(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"bridge-denial-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor,
            pool_id,
            epoch_id,
            "bridge-denial",
            wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor,
            epoch_id,
            snapshot_id,
            expected="500",
            observed="500",
            source_fresh_at=fresh_at,
        )
        request_id = f"bridge-denial-{uuid.uuid4().hex[:8]}"
        client_order_id = f"{request_id}-client"
        instrument = "DOGEUSDT-PERP.BINANCE"
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor,
            pool_key,
            request_id,
            client_order_id,
            instrument,
            strategy_id="S3",
            trader_id="MacheteV8b_NT-S3",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3',%s,%s,'LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key, request_id, instrument),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.activate_strategy_instrument_claim(%s,%s)",
            (reservation["reservation_id"], client_order_id),
        )
        assert cursor.fetchone()[0]["state"] == "SUBMITTING"
        cursor.execute("RESET ROLE")

        # Exact live bridge shape: NT StrategyId authority, with no Phase-4
        # pool/epoch or position-side enrichment on the legacy event row.
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,reconciliation,ts_event,ts_init) VALUES("
            "'DENIED','TRADER','MacheteV8b_NT-S3',%s,%s,NULL,false,"
            "1700000000000000990,1700000000000000991) RETURNING id",
            (instrument, client_order_id),
        )
        denial_id = cursor.fetchone()[0]
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
            (reservation["reservation_id"],),
        )
        result = cursor.fetchone()[0]
        assert result["state"] == "RELEASED"
        assert result["proof_order_event_id"] == denial_id


def test_live_bridge_route_attempt_blocks_cleanup_and_invalidates_late_replay(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"bridge-route-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor,
            pool_id,
            epoch_id,
            "bridge-route",
            wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor,
            epoch_id,
            snapshot_id,
            expected="500",
            observed="500",
            source_fresh_at=fresh_at,
        )
        native_strategy_id = "MacheteV8b_NT-S3"

        def reserve_and_deny(label, instrument):
            request_id = f"{label}-{uuid.uuid4().hex[:8]}"
            client_order_id = f"{request_id}-client"
            cursor.execute("SET ROLE strategy_user")
            _entry_intent(
                cursor,
                pool_key,
                request_id,
                client_order_id,
                instrument,
                strategy_id="S3",
                trader_id=native_strategy_id,
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG',"
                "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
                (pool_key, request_id, instrument),
            )
            reservation = cursor.fetchone()[0]
            cursor.execute(
                "SELECT public.activate_strategy_instrument_claim(%s,%s)",
                (reservation["reservation_id"], client_order_id),
            )
            cursor.fetchone()
            cursor.execute("RESET ROLE")
            cursor.execute(
                "INSERT INTO order_events("
                "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_order_id,reconciliation,ts_event,ts_init) VALUES("
                "'DENIED','TRADER',%s,%s,%s,NULL,false,"
                "1700000000000000994,1700000000000000995) RETURNING id",
                (native_strategy_id, instrument, client_order_id),
            )
            return reservation, client_order_id

        routed, routed_client = reserve_and_deny(
            "routed-before-denial",
            "ADAUSDT-PERP.BINANCE",
        )
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,reconciliation,ts_event,ts_init) VALUES("
            "'SUBMITTED','TRADER',%s,'ADAUSDT-PERP.BINANCE',%s,"
            "'routed-venue',false,1700000000000000996,1700000000000000997)",
            (native_strategy_id, routed_client),
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="exact no-route proof"):
            cursor.execute(
                "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
                (routed["reservation_id"],),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state FROM capital_reservations WHERE reservation_id=%s",
            (routed["reservation_id"],),
        )
        assert cursor.fetchone() == ("SUBMITTING",)
        cursor.execute(
            "SELECT lifecycle_state,active FROM strategy_instrument_claims "
            "WHERE claim_id=%s",
            (routed["claim_id"],),
        )
        assert cursor.fetchone() == ("ACTIVE", True)

        late, late_client = reserve_and_deny(
            "late-route",
            "XRPUSDT-PERP.BINANCE",
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
            (late["reservation_id"],),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,reconciliation,ts_event,ts_init) VALUES("
            "'SUBMITTED','TRADER',%s,'XRPUSDT-PERP.BINANCE',%s,"
            "'late-venue',false,1700000000000000998,1700000000000000999)",
            (native_strategy_id, late_client),
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="exact no-route proof"):
            cursor.execute(
                "SELECT public.release_proven_unsubmitted_strategy_reservation(%s)",
                (late["reservation_id"],),
            )


def test_live_fill_consumption_accepts_exact_bridge_native_strategy_identity(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"bridge-fill-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor,
            pool_id,
            epoch_id,
            "bridge-fill",
            wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor,
            epoch_id,
            snapshot_id,
            expected="500",
            observed="500",
            source_fresh_at=fresh_at,
        )
        request_id = f"bridge-fill-{uuid.uuid4().hex[:8]}"
        client_order_id = f"{request_id}-client"
        instrument = "DOGEUSDT-PERP.BINANCE"
        native_strategy_id = "MacheteV8b_NT-S3"
        venue_order_id = f"venue-{uuid.uuid4().hex[:8]}"
        venue_fill_id = f"fill-{uuid.uuid4().hex[:8]}"
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor,
            pool_key,
            request_id,
            client_order_id,
            instrument,
            strategy_id="S3",
            trader_id=native_strategy_id,
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3',%s,%s,'LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key, request_id, instrument),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.activate_strategy_instrument_claim(%s,%s)",
            (reservation["reservation_id"], client_order_id),
        )
        cursor.fetchone()
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted(%s,%s,%s)",
            (reservation["reservation_id"], client_order_id, venue_order_id),
        )
        assert cursor.fetchone()[0]["state"] == "SUBMITTED"
        cursor.execute("RESET ROLE")

        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,last_qty,ts_event,ts_init) VALUES("
            "'FILLED','TRADER',%s,%s,%s,%s,1,"
            "1700000000000000992,1700000000000000993) RETURNING id",
            (native_strategy_id, instrument, client_order_id, venue_order_id),
        )
        fill_event_id = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.record_strategy_fill_evidence("
            "%s,%s,%s,%s,%s,%s,%s,%s,NULL,%s,%s,'LONG',"
            "NULL,NULL,NULL,NULL,NULL,NULL)",
            (
                fill_event_id,
                pool_key,
                native_strategy_id,
                client_order_id,
                instrument,
                venue_order_id,
                venue_fill_id,
                venue_fill_id,
                f"{instrument}-LONG",
                f"{instrument}-LONG",
            ),
        )
        assert cursor.fetchone() == (fill_event_id,)
        cursor.execute(
            "SELECT strategy_id,pool_id,epoch_id FROM order_events WHERE id=%s",
            (fill_event_id,),
        )
        assert cursor.fetchone() == (native_strategy_id, pool_id, epoch_id)

        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation(%s,%s,%s,10,NULL)",
            (reservation["reservation_id"], venue_order_id, venue_fill_id),
        )
        consumed = cursor.fetchone()[0]
        assert consumed["state"] == "FILLED"
        assert Decimal(consumed["held_quantity"]) == Decimal("0")


def test_live_fill_consumption_is_cumulative_exact_and_replay_identity_precedes_replay(
    accounting_journal_pg,  # noqa: F811
):
    psycopg2 = pytest.importorskip("psycopg2")
    name, connection = accounting_journal_pg
    pool_key = f"fill-cumulative-{uuid.uuid4().hex[:8]}"
    instrument = "DOTUSDT-PERP.BINANCE"
    native_strategy_id = "MacheteV8b_NT-S3"
    client_order_id = "fill-cumulative-client"
    venue_order_id = "fill-cumulative-venue"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "fill-cumulative", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        reservation = _submitting_reservation(
            cursor, pool_key, "fill-cumulative", client_order_id, instrument,
            trader_id=native_strategy_id, quantity="3", notional="10", leverage="10",
        )
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted(%s,%s,%s)",
            (reservation["reservation_id"], client_order_id, venue_order_id),
        )
        assert cursor.fetchone()[0]["state"] == "SUBMITTED"
        cursor.execute("RESET ROLE")

        results = []
        persisted_results = []
        for index in range(1, 4):
            fill_id = f"fill-cumulative-{index}"
            cursor.execute(
                "INSERT INTO order_events("
                "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_order_id,venue_fill_id,last_qty,ts_event,ts_init,pool_id,"
                "epoch_id,position_side) VALUES("
                "'FILLED','TRADER',%s,%s,%s,%s,%s,1,%s,%s,%s,%s,'LONG')",
                (
                    native_strategy_id, instrument, client_order_id, venue_order_id,
                    fill_id, 1700000000000010200 + index * 2,
                    1700000000000010201 + index * 2, pool_id, epoch_id,
                ),
            )
            cursor.execute("SET ROLE strategy_user")
            cursor.execute(
                "SELECT public.consume_strategy_reservation(%s,%s,%s,999,NULL)",
                (reservation["reservation_id"], venue_order_id, fill_id),
            )
            results.append(cursor.fetchone()[0])
            cursor.execute("RESET ROLE")
            cursor.execute(
                "SELECT state,held_quantity,committed_quantity "
                "FROM capital_reservations WHERE reservation_id=%s",
                (reservation["reservation_id"],),
            )
            persisted_results.append(cursor.fetchone())
        assert [result["state"] for result in results] == [
            "PARTIALLY_FILLED", "PARTIALLY_FILLED", "FILLED",
        ]
        assert [result[2] for result in persisted_results] == [
            Decimal("0.333333333333333333"),
            Decimal("0.666666666666666667"),
            Decimal("1.000000000000000000"),
        ]
        assert [result[1] for result in persisted_results] == [
            Decimal("0.666666666666666667"),
            Decimal("0.333333333333333333"),
            Decimal("0E-18"),
        ]

        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.consume_strategy_reservation(%s,%s,%s,0,NULL)",
            (reservation["reservation_id"], venue_order_id, "fill-cumulative-3"),
        )
        replay = cursor.fetchone()[0]
        assert replay["replayed"] is True
        for bad_order, bad_fill in (
            (None, "fill-cumulative-3"),
            (f" {venue_order_id}", "fill-cumulative-3"),
            ("wrong-venue", "fill-cumulative-3"),
            (venue_order_id, None),
            (venue_order_id, " fill-cumulative-3"),
            (venue_order_id, "wrong-fill"),
        ):
            with pytest.raises(
                Exception,
                match="partial fill identity|persisted exact fill evidence",
            ):
                cursor.execute(
                    "SELECT public.consume_strategy_reservation(%s,%s,%s,0,NULL)",
                    (reservation["reservation_id"], bad_order, bad_fill),
                )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,held_quantity,committed_quantity,"
            "jsonb_array_length(consumed_fill_evidence) FROM capital_reservations "
            "WHERE reservation_id=%s", (reservation["reservation_id"],),
        )
        assert cursor.fetchone() == (
            "FILLED", Decimal("0E-18"), Decimal("1.000000000000000000"), 3,
        )

    dsn = (
        "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:"
        f"{_mapped_port(name)}/nt_trading"
    )
    restarted = psycopg2.connect(dsn, connect_timeout=10)
    restarted.autocommit = True
    try:
        with restarted.cursor() as cursor:
            cursor.execute("SET ROLE strategy_user")
            cursor.execute(
                "SELECT public.consume_strategy_reservation(%s,%s,%s,0,NULL)",
                (reservation["reservation_id"], venue_order_id, "fill-cumulative-2"),
            )
            replay = cursor.fetchone()[0]
            assert replay["replayed"] is True
            assert replay["state"] == "FILLED"
    finally:
        restarted.close()


@pytest.mark.parametrize(
    ("label", "quantity", "notional", "leverage", "fill_quantity"),
    (
        ("tiny-rounds-zero", "3", "0.000000000000000001", "1", "1"),
        ("overfill", "1", "10", "10", "1.000000000000000001"),
        ("unrepresentable", "2", "10", "10", "1.0000000000000000001"),
    ),
)
def test_live_fill_consumption_rejects_nonpositive_overfill_and_unrepresentable_deltas(
    accounting_journal_pg, label, quantity, notional, leverage, fill_quantity,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"fill-invalid-{label}-{uuid.uuid4().hex[:8]}"
    instrument = f"{label.replace('-', '').upper()}USDT-PERP.BINANCE"
    native_strategy_id = "MacheteV8b_NT-S3"
    client_order_id = f"fill-invalid-{label}-client"
    venue_order_id = f"fill-invalid-{label}-venue"
    venue_fill_id = f"fill-invalid-{label}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, f"fill-invalid-{label}", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        reservation = _submitting_reservation(
            cursor, pool_key, f"fill-invalid-{label}", client_order_id, instrument,
            trader_id=native_strategy_id, quantity=quantity, notional=notional,
            leverage=leverage,
        )
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitted(%s,%s,%s)",
            (reservation["reservation_id"], client_order_id, venue_order_id),
        )
        cursor.fetchone()
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO order_events("
            "event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,venue_fill_id,last_qty,ts_event,ts_init,pool_id,epoch_id,"
            "position_side) VALUES("
            "'FILLED','TRADER',%s,%s,%s,%s,%s,%s,"
            "1700000000000010300,1700000000000010301,%s,%s,'LONG')",
            (
                native_strategy_id, instrument, client_order_id, venue_order_id,
                venue_fill_id, Decimal(fill_quantity), pool_id, epoch_id,
            ),
        )
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="partial fill identity or requirement"):
            cursor.execute(
                "SELECT public.consume_strategy_reservation(%s,%s,%s,999,NULL)",
                (reservation["reservation_id"], venue_order_id, venue_fill_id),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,held_quantity,committed_quantity,consumed_fill_evidence "
            "FROM capital_reservations WHERE reservation_id=%s",
            (reservation["reservation_id"],),
        )
        state, held, committed, evidence = cursor.fetchone()
        assert state == "SUBMITTED"
        assert held == Decimal(notional) / Decimal(leverage)
        assert committed == Decimal("0E-18")
        assert evidence == []


def test_live_symbol_lease_release_requires_durable_post_mutation_readback(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"lease-readback-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        before_lease = datetime.now(timezone.utc)
        before_text = before_lease.isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "lease-before", wallet="500",
            fetched_at=before_text, raw_payload={"open_orders": [], "positions": []},
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=before_text,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "lease-readback-held", "lease-readback-held-client",
            "BTCUSDT-PERP.BINANCE", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','lease-readback-held','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        held_reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'BTCUSDT-PERP.BINANCE','S3','runner-held',"
            "clock_timestamp()+interval '4 minutes')",
            (held_reservation["reservation_id"], pool_key),
        )
        held_lease = cursor.fetchone()[0]
        with pytest.raises(Exception, match="permission denied"):
            cursor.execute(
                "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
                (held_lease["lease_id"], before_lease),
            )
        cursor.execute("RESET ROLE")


        cursor.execute("SET ROLE accounting_coordinator")
        for invalid_readback in (
            before_lease,
            datetime.now(timezone.utc),
            datetime.now(timezone.utc) + timedelta(seconds=10),
        ):
            with pytest.raises(Exception, match="durable signed readback"):
                cursor.execute(
                    "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
                    (held_lease["lease_id"], invalid_readback),
                )
        cursor.execute("RESET ROLE")

        held_empty_at = datetime.now(timezone.utc)
        held_empty_text = held_empty_at.isoformat()
        held_empty_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-held-empty", wallet="500",
            fetched_at=held_empty_text,
            raw_payload={"open_orders": [], "positions": []},
        )
        _reconcile(
            cursor, epoch_id, held_empty_snapshot, expected="500", observed="500",
            source_fresh_at=held_empty_text,
        )
        cursor.execute("SET ROLE accounting_coordinator")
        with pytest.raises(Exception, match="durable signed readback"):
            cursor.execute(
                "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
                (held_lease["lease_id"], held_empty_at),
            )
        cursor.execute("RESET ROLE")

        held_wrong_at = datetime.now(timezone.utc)
        held_wrong_text = held_wrong_at.isoformat()
        held_wrong_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-held-wrong", wallet="500",
            fetched_at=held_wrong_text,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "BTCUSDT", "position_side": "LONG", "quantity": "0",
                    "leverage": "5", "margin_mode": "ISOLATED",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, held_wrong_snapshot, expected="500", observed="500",
            source_fresh_at=held_wrong_text,
        )
        cursor.execute("SET ROLE accounting_coordinator")
        with pytest.raises(Exception, match="durable signed readback"):
            cursor.execute(
                "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
                (held_lease["lease_id"], held_wrong_at),
            )
        cursor.execute("RESET ROLE")

        held_fresh = datetime.now(timezone.utc)
        held_fresh_text = held_fresh.isoformat()
        held_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-held-fresh", wallet="500",
            fetched_at=held_fresh_text,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "BTCUSDT", "position_side": "LONG", "quantity": "0",
                    "leverage": "10", "margin_mode": "ISOLATED",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, held_snapshot, expected="500", observed="500",
            source_fresh_at=held_fresh_text,
        )
        cursor.execute("SET ROLE accounting_coordinator")
        cursor.execute(
            "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
            (held_lease["lease_id"], held_fresh),
        )
        released = cursor.fetchone()[0]
        assert released["state"] == "RELEASED"
        assert released["replayed"] is False
        cursor.execute(
            "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
            (held_lease["lease_id"], held_fresh),
        )
        assert cursor.fetchone()[0]["replayed"] is True
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.activate_strategy_instrument_claim(%s,%s)",
            (held_reservation["reservation_id"], "lease-readback-held-client"),
        )
        assert cursor.fetchone()[0]["state"] == "SUBMITTING"
        cursor.execute("RESET ROLE")

        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "lease-readback-mutating",
            "lease-readback-mutating-client", "ETHUSDT-PERP.BINANCE",
            notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','lease-readback-mutating','ETHUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        mutating_reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'ETHUSDT-PERP.BINANCE','S3','runner-mutating',"
            "clock_timestamp()+interval '4 minutes')",
            (mutating_reservation["reservation_id"], pool_key),
        )
        mutating_lease = cursor.fetchone()[0]
        assert _validate_symbol_mutation(
            cursor, mutating_lease["lease_id"], 1, "runner-mutating",
            "ETHUSDT-PERP.BINANCE",
        )["state"] == "MUTATING"
        with pytest.raises(Exception, match="claim activation or reservation hold is stale"):
            cursor.execute(
                "SELECT public.activate_strategy_instrument_claim(%s,%s)",
                (
                    mutating_reservation["reservation_id"],
                    "lease-readback-mutating-client",
                ),
            )
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE accounting_coordinator")
        with pytest.raises(Exception, match="durable signed readback"):
            cursor.execute(
                "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
                (mutating_lease["lease_id"], held_fresh),
            )
        cursor.execute("RESET ROLE")

        cursor.execute(
            "UPDATE symbol_risk_configuration_leases SET created_at="
            "clock_timestamp()-interval '45 seconds',updated_at="
            "clock_timestamp()-interval '40 seconds' WHERE lease_id=%s",
            (mutating_lease["lease_id"],),
        )
        stale_at = datetime.now(timezone.utc) - timedelta(seconds=35)
        stale_text = stale_at.isoformat()
        stale_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-mutating-stale", wallet="500",
            fetched_at=stale_text,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "ETHUSDT", "position_side": "LONG", "quantity": "0",
                    "leverage": "10", "margin_mode": "ISOLATED",
                }],
            },
        )
        with pytest.raises(Exception, match="watermark coverage must not regress"):
            _reconcile(
                cursor, epoch_id, stale_snapshot, expected="500", observed="500",
                source_fresh_at=stale_text,
            )
        cursor.execute("SET ROLE accounting_coordinator")
        with pytest.raises(Exception, match="durable signed readback"):
            cursor.execute(
                "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
                (mutating_lease["lease_id"], stale_at),
            )
        cursor.execute("RESET ROLE")

        wrong_at = datetime.now(timezone.utc)
        wrong_text = wrong_at.isoformat()
        wrong_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-mutating-wrong", wallet="500",
            fetched_at=wrong_text,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "ETHUSDT", "position_side": "LONG", "quantity": "0",
                    "leverage": "5", "margin_mode": "ISOLATED",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, wrong_snapshot, expected="500", observed="500",
            source_fresh_at=wrong_text,
        )
        cursor.execute("SET ROLE accounting_coordinator")
        with pytest.raises(Exception, match="durable signed readback"):
            cursor.execute(
                "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
                (mutating_lease["lease_id"], wrong_at),
            )
        cursor.execute("RESET ROLE")

        valid_at = datetime.now(timezone.utc)
        valid_text = valid_at.isoformat()
        valid_snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-mutating-valid", wallet="500",
            fetched_at=valid_text,
            raw_payload={
                "open_orders": [],
                "positions": [{
                    "symbol": "ETHUSDT", "position_side": "LONG", "quantity": "0",
                    "leverage": "10", "margin_mode": "ISOLATED",
                }],
            },
        )
        _reconcile(
            cursor, epoch_id, valid_snapshot, expected="500", observed="500",
            source_fresh_at=valid_text,
        )
        cursor.execute("SET ROLE accounting_coordinator")
        cursor.execute(
            "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
            (mutating_lease["lease_id"], valid_at),
        )
        assert cursor.fetchone()[0]["state"] == "RELEASED"
        cursor.execute("RESET ROLE")

        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "lease-readback-expired",
            "lease-readback-expired-client", "ADAUSDT-PERP.BINANCE",
            notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','lease-readback-expired','ADAUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        expired_reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'ADAUSDT-PERP.BINANCE','S3','runner-expired',"
            "clock_timestamp()+interval '4 minutes')",
            (expired_reservation["reservation_id"], pool_key),
        )
        expired_lease = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE symbol_risk_configuration_leases SET expires_at="
            "clock_timestamp()-interval '1 second' WHERE lease_id=%s",
            (expired_lease["lease_id"],),
        )
        cursor.execute("SET ROLE accounting_coordinator")
        cursor.execute(
            "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
            (expired_lease["lease_id"], valid_at),
        )
        expired = cursor.fetchone()[0]
        assert expired["state"] == "RECOVERY_REQUIRED"
        assert expired["replayed"] is False
        cursor.execute("RESET ROLE")


def test_live_strategy_foreground_completion_releases_exact_owned_lease_before_activation(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"foreground-completion-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "foreground-completion", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )

        def reserve_and_lease(label, instrument, owner):
            request_id = f"foreground-{label}"
            client_order_id = f"{request_id}-client"
            _entry_intent(
                cursor, pool_key, request_id, client_order_id, instrument,
                notional="100", leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, request_id, instrument),
            )
            reservation = cursor.fetchone()[0]
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3',%s,clock_timestamp()+interval '4 minutes')",
                (reservation["reservation_id"], pool_key, instrument, owner),
            )
            return reservation, cursor.fetchone()[0], client_order_id

        cursor.execute("SET ROLE strategy_user")
        held_reservation, held_lease, held_client = reserve_and_lease(
            "held", "BTCUSDT-PERP.BINANCE", "runner-held",
        )
        with pytest.raises(Exception, match="claim activation or reservation hold is stale"):
            cursor.execute(
                "SELECT public.activate_strategy_instrument_claim(%s,%s)",
                (held_reservation["reservation_id"], held_client),
            )
        held_readback = datetime.now(timezone.utc)
        held_completed = _complete_symbol_risk(
            cursor, held_lease, "runner-held", "BTCUSDT-PERP.BINANCE",
            readback_at=held_readback,
        )
        assert held_completed["state"] == "RELEASED"
        assert held_completed["replayed"] is False
        cursor.execute(
            "SELECT public.activate_strategy_instrument_claim(%s,%s)",
            (held_reservation["reservation_id"], held_client),
        )
        assert cursor.fetchone()[0]["state"] == "SUBMITTING"
        replay = _complete_symbol_risk(
            cursor, held_lease, "runner-held", "BTCUSDT-PERP.BINANCE",
            readback_at=held_readback,
        )
        assert replay["state"] == "RELEASED" and replay["replayed"] is True
        with pytest.raises(Exception, match="replay conflicts"):
            _complete_symbol_risk(
                cursor, held_lease, "runner-held", "BTCUSDT-PERP.BINANCE",
                readback_at=held_readback + timedelta(microseconds=1),
            )

        mutating_reservation, mutating_lease, mutating_client = reserve_and_lease(
            "mutating", "ETHUSDT-PERP.BINANCE", "runner-mutating",
        )
        mutation = _validate_symbol_mutation(
            cursor, mutating_lease["lease_id"], mutating_lease["fencing_generation"],
            "runner-mutating", "ETHUSDT-PERP.BINANCE",
        )
        assert mutation["state"] == "MUTATING"
        mutating_completed = _complete_symbol_risk(
            cursor, mutating_lease, "runner-mutating", "ETHUSDT-PERP.BINANCE",
            readback_at=datetime.now(timezone.utc),
        )
        assert mutating_completed["state"] == "RELEASED"
        cursor.execute(
            "SELECT public.activate_strategy_instrument_claim(%s,%s)",
            (mutating_reservation["reservation_id"], mutating_client),
        )
        assert cursor.fetchone()[0]["state"] == "SUBMITTING"

        _, partial_lease, _ = reserve_and_lease(
            "partial", "SOLUSDT-PERP.BINANCE", "runner-partial",
        )
        partial = _validate_symbol_mutation(
            cursor, partial_lease["lease_id"], partial_lease["fencing_generation"],
            "runner-partial", "SOLUSDT-PERP.BINANCE", step_index=1,
            plan_order=("MARGIN_TYPE", "LEVERAGE"),
        )
        assert partial["last_validated_step"] == 1
        partial_completion = _complete_symbol_risk(
            cursor, partial_lease, "runner-partial", "SOLUSDT-PERP.BINANCE",
            readback_at=datetime.now(timezone.utc),
        )
        assert partial_completion["state"] == "RECOVERY_REQUIRED"
        assert "incomplete" in partial_completion["block_reason"]

        _, wrong_lease, _ = reserve_and_lease(
            "wrong", "ADAUSDT-PERP.BINANCE", "runner-wrong",
        )
        with pytest.raises(Exception, match="identity or fence conflicts"):
            _complete_symbol_risk(
                cursor, wrong_lease, "other-runner", "ADAUSDT-PERP.BINANCE",
            )
        with pytest.raises(Exception, match="exact fresh signed readback"):
            _complete_symbol_risk(
                cursor, wrong_lease, "runner-wrong", "ADAUSDT-PERP.BINANCE",
                leverage="9",
            )
        with pytest.raises(Exception, match="exact fresh signed readback"):
            _complete_symbol_risk(
                cursor, wrong_lease, "runner-wrong", "ADAUSDT-PERP.BINANCE",
                margin_mode="isolated",
            )
        with pytest.raises(Exception, match="exact fresh signed readback"):
            _complete_symbol_risk(
                cursor, wrong_lease, "runner-wrong", "ADAUSDT-PERP.BINANCE",
                readback_at=datetime.now(timezone.utc) - timedelta(seconds=31),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state FROM symbol_risk_configuration_leases WHERE lease_id=%s",
            (wrong_lease["lease_id"],),
        )
        assert cursor.fetchone() == ("HELD",)

        cursor.execute("SET ROLE strategy_user")
        _, expired_lease, _ = reserve_and_lease(
            "expired", "XRPUSDT-PERP.BINANCE", "runner-expired",
        )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE symbol_risk_configuration_leases SET expires_at="
            "clock_timestamp()-interval '1 second' WHERE lease_id=%s",
            (expired_lease["lease_id"],),
        )
        cursor.execute("SET ROLE strategy_user")
        expired = _complete_symbol_risk(
            cursor, expired_lease, "runner-expired", "XRPUSDT-PERP.BINANCE",
        )
        assert expired["state"] == "RECOVERY_REQUIRED"
        assert "expired" in expired["block_reason"]
        cursor.execute("RESET ROLE")


def test_live_null_generation_rejects_every_lease_state_without_mutation(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"null-generation-{uuid.uuid4().hex[:8]}"
    states = ("HELD", "MUTATING", "RECOVERY_REQUIRED", "RELEASED")
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        leases = {}
        for index, state in enumerate(states):
            confirmed_at = datetime.now(timezone.utc) if state == "RELEASED" else None
            cursor.execute(
                "INSERT INTO symbol_risk_configuration_leases("
                "pool_id,epoch_id,pool_key,instrument_id,owner_strategy_id,"
                "owner_instance_id,state,fencing_generation,expires_at,"
                "recovery_reason,confirmed_at) VALUES("
                "%s,%s,%s,%s,'S3','null-generation-owner',%s,1,"
                "clock_timestamp()+interval '5 minutes',%s,%s) RETURNING lease_id",
                (
                    pool_id, epoch_id, pool_key, f"NULLGEN{index}USDT-PERP.BINANCE",
                    state, "null generation replay" if state == "RELEASED" else None,
                    confirmed_at,
                ),
            )
            leases[state] = (cursor.fetchone()[0], confirmed_at)

        cursor.execute("SET ROLE accounting_coordinator")
        for state in states:
            lease_id, confirmed_at = leases[state]
            with pytest.raises(Exception, match="symbol lease fencing conflict"):
                cursor.execute(
                    "SELECT public.release_symbol_risk_configuration(%s,NULL,%s)",
                    (lease_id, confirmed_at or datetime.now(timezone.utc)),
                )
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE accounting_manager")
        for state in states:
            lease_id, confirmed_at = leases[state]
            with pytest.raises(Exception, match="symbol lease recovery fencing conflict"):
                cursor.execute(
                    "SELECT public.recover_symbol_risk_configuration("
                    "%s,NULL,%s,%s)",
                    (
                        lease_id, confirmed_at or datetime.now(timezone.utc),
                        "null generation replay",
                    ),
                )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,fencing_generation,recovery_reason,confirmed_at "
            "FROM symbol_risk_configuration_leases WHERE pool_id=%s "
            "ORDER BY instrument_id",
            (pool_id,),
        )
        actual = cursor.fetchall()
        expected = sorted(
            (
                state, 1,
                "null generation replay" if state == "RELEASED" else None,
                confirmed_at,
            )
            for state, (_, confirmed_at) in leases.items()
        )
        assert sorted(actual) == expected


def test_live_repository_cross_alias_release_recovery_and_replay(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"cross-readback-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        initial_at = datetime.now(timezone.utc).isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "cross-readback-initial", wallet="500",
            fetched_at=initial_at,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=initial_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "cross-release", "cross-release-client",
            "BTCUSDT-PERP.BINANCE", notional="100", leverage="10",
            margin_mode="CROSS",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','cross-release','BTCUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        release_reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'BTCUSDT-PERP.BINANCE','S3','cross-release-runner',"
            "clock_timestamp()+interval '4 minutes')",
            (release_reservation["reservation_id"], pool_key),
        )
        release_lease = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")

    release_observation = _futures_observation(
        "cross-release",
        observed_at=datetime.now(timezone.utc) + timedelta(milliseconds=500),
        positions=(
            SignedFuturesPositionEvidence(
                symbol="BTCUSDT", position_side="LONG", quantity=Decimal("0E-18"),
                leverage=Decimal("10"), margin_mode="CROSSED",
            ),
        ),
    )
    _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id,
        observation=release_observation, entry_authorization=True,
    )
    release_readback_at = datetime.fromtimestamp(
        release_observation.fetched_at_ms / 1000, tz=timezone.utc,
    )
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT raw_payload->'positions'->0->>'margin_mode' "
            "FROM venue_account_snapshots WHERE raw_payload_hash=%s",
            (release_observation.raw_payload_hash,),
        )
        assert cursor.fetchone() == ("CROSSED",)
        cursor.execute("SET ROLE accounting_coordinator")
        cursor.execute(
            "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
            (release_lease["lease_id"], release_readback_at),
        )
        released = cursor.fetchone()[0]
        assert released["state"] == "RELEASED"
        assert released["replayed"] is False
        cursor.execute(
            "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
            (release_lease["lease_id"], release_readback_at),
        )
        assert cursor.fetchone()[0]["replayed"] is True
        cursor.execute("RESET ROLE")

        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "cross-recovery", "cross-recovery-client",
            "ETHUSDT-PERP.BINANCE", notional="100", leverage="10",
            margin_mode="CROSSED",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','cross-recovery','ETHUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        recovery_reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'ETHUSDT-PERP.BINANCE','S3','cross-recovery-runner',"
            "clock_timestamp()+interval '4 minutes')",
            (recovery_reservation["reservation_id"], pool_key),
        )
        recovery_lease = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE symbol_risk_configuration_leases SET expires_at="
            "clock_timestamp()-interval '1 second' WHERE lease_id=%s",
            (recovery_lease["lease_id"],),
        )
        cursor.execute("SET ROLE accounting_coordinator")
        cursor.execute(
            "SELECT public.release_symbol_risk_configuration(%s,1,%s)",
            (recovery_lease["lease_id"], release_readback_at),
        )
        assert cursor.fetchone()[0]["state"] == "RECOVERY_REQUIRED"
        cursor.execute("RESET ROLE")

    recovery_observation = _futures_observation(
        "cross-recovery",
        observed_at=datetime.now(timezone.utc) + timedelta(milliseconds=500),
        positions=(
            SignedFuturesPositionEvidence(
                symbol="ETHUSDT", position_side="LONG", quantity=Decimal("0E-18"),
                leverage=Decimal("10"), margin_mode="CROSS",
            ),
        ),
    )
    _persist_signed_reconciliation(
        connection, pool_id=pool_id, epoch_id=epoch_id,
        observation=recovery_observation, entry_authorization=True,
    )
    recovery_readback_at = datetime.fromtimestamp(
        recovery_observation.fetched_at_ms / 1000, tz=timezone.utc,
    )
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT raw_payload->'positions'->0->>'margin_mode' "
            "FROM venue_account_snapshots WHERE raw_payload_hash=%s",
            (recovery_observation.raw_payload_hash,),
        )
        assert cursor.fetchone() == ("CROSS",)
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.recover_symbol_risk_configuration(%s,1,%s,%s)",
            (
                recovery_lease["lease_id"], recovery_readback_at,
                "signed cross alias recovery",
            ),
        )
        recovered = cursor.fetchone()[0]
        assert recovered["state"] == "RELEASED"
        assert recovered["replayed"] is False
        cursor.execute(
            "SELECT public.recover_symbol_risk_configuration(%s,1,%s,%s)",
            (
                recovery_lease["lease_id"], recovery_readback_at,
                "signed cross alias recovery",
            ),
        )
        assert cursor.fetchone()[0]["replayed"] is True
        cursor.execute("RESET ROLE")


def test_live_reused_active_claim_accepts_case_varied_pool_alias_through_mutation(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"claim-case-alias-{uuid.uuid4().hex[:8]}"
    pool_alias = pool_key.upper()
    instrument = "BTCUSDT-PERP.BINANCE"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "claim-case-alias", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "case-alias-origin", "case-alias-origin-client",
            instrument, position_side="LONG", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','case-alias-origin',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_key, instrument),
        )
        origin = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.mark_strategy_reservation_submitting(%s,%s)",
            (origin["reservation_id"], "case-alias-origin-client"),
        )
        assert cursor.fetchone()[0]["claim_state"] == "ACTIVE"

        _entry_intent(
            cursor, pool_alias, "case-alias-reuse", "case-alias-reuse-client",
            instrument, position_side="LONG", notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','case-alias-reuse',%s,'LONG','ENTRY_INCREASE','BUY',"
            "clock_timestamp()+interval '5 minutes')",
            (pool_alias, instrument),
        )
        reused = cursor.fetchone()[0]
        assert reused["claim_id"] == origin["claim_id"]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT c.pool_key,r.pool_key,c.lifecycle_state "
            "FROM strategy_instrument_claims c "
            "JOIN capital_reservations r ON r.claim_id=c.claim_id "
            "WHERE r.reservation_id=%s",
            (reused["reservation_id"],),
        )
        assert cursor.fetchone() == (pool_key, pool_alias, "ACTIVE")
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,%s,'S3','case-alias-runner',"
            "clock_timestamp()+interval '4 minutes')",
            (reused["reservation_id"], pool_alias.swapcase(), instrument),
        )
        lease = cursor.fetchone()[0]
        validated = _validate_symbol_mutation(
            cursor, lease["lease_id"], 1, "case-alias-runner", instrument,
        )
        assert validated["authorized"] is True
        assert validated["state"] == "MUTATING"
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,recovery_reason FROM symbol_risk_configuration_leases "
            "WHERE lease_id=%s", (lease["lease_id"],),
        )
        assert cursor.fetchone() == ("MUTATING", None)


def test_live_signed_reconciliation_releases_lease_through_repository_after_restart(
    accounting_journal_pg, monkeypatch,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"lease-repository-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        initial_at = datetime.now(timezone.utc)
        initial_text = initial_at.isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "lease-repository-initial", wallet="500",
            fetched_at=initial_text,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=initial_text,
        )
        cursor.execute("SET ROLE strategy_user")
        _entry_intent(
            cursor, pool_key, "lease-repository-request",
            "lease-repository-client", "SOLUSDT-PERP.BINANCE",
            notional="100", leverage="10",
        )
        cursor.execute(
            "SELECT public.reserve_strategy_capital("
            "%s,'S3','lease-repository-request','SOLUSDT-PERP.BINANCE','LONG',"
            "'ENTRY_INCREASE','BUY',clock_timestamp()+interval '5 minutes')",
            (pool_key,),
        )
        reservation = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.authorize_symbol_risk_configuration("
            "%s,%s,'SOLUSDT-PERP.BINANCE','S3','runner-repository',"
            "clock_timestamp()+interval '4 minutes')",
            (reservation["reservation_id"], pool_key),
        )
        lease = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="permission denied"):
            cursor.execute(
                "SELECT public.read_symbol_risk_configuration_release_candidates("
                "%s,%s,%s)", (pool_id, epoch_id, initial_at),
            )
        cursor.execute("RESET ROLE")

    signed_at = datetime.now(timezone.utc) + timedelta(milliseconds=500)
    signed_at_ms = int(signed_at.timestamp() * 1000)
    responses = {
        "/fapi/v2/account": {
            "multiAssetsMargin": False,
            "assets": [{
                "asset": "USDT", "walletBalance": "500",
                "updateTime": signed_at_ms,
            }],
            "totalMarginBalance": "500", "totalUnrealizedProfit": "0",
            "availableBalance": "500",
            "positions": [{
                "symbol": "SOLUSDT", "positionSide": "LONG",
                "positionAmt": "0", "leverage": "10",
                "marginType": "isolated",
            }],
        },
        "/fapi/v1/positionSide/dual": {"dualSidePosition": True},
        "/fapi/v1/openOrders": [],
        "/fapi/v1/openAlgoOrders": [],
    }
    monkeypatch.setattr(
        venue_binance, "_source_signed_get",
        lambda _host, _key, _sign, path, _params, *, timeout: responses[path],
    )
    monkeypatch.setattr(venue_binance.time, "time", lambda: signed_at_ms / 1000)
    observation = venue_binance.fetch_futures_account_observation(
        api_key="key", api_secret="secret",
    )
    assert observation is not None
    signed_readback_at = datetime.fromtimestamp(
        observation.fetched_at_ms / 1000, tz=timezone.utc,
    )
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE accounting_coordinator")
    writer = coordinator_repository.AccountingRepository(
        connection, revision="lease-repository-production-path",
    )
    snapshot_id = writer.persist_account_snapshot(
        str(pool_id), str(epoch_id), observation, freshness_state="FRESH",
    )
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT cursor_event_time FROM accounting_ingestion_watermarks "
            "WHERE pool_id=%s AND epoch_id=%s "
            "AND source_endpoint='binance_fapi_v1_income'",
            (pool_id, epoch_id),
        )
        income_covered_through = cursor.fetchone()[0]
    writer.record_futures_reconciliation_with_settlement(
        epoch_id=str(epoch_id), currency="USDT", asset="USDT",
        source_snapshot_id=snapshot_id,
        projection_assertion=Decimal("500"),
        source_fresh_at=signed_readback_at,
        income_covered_through=income_covered_through,
        requested_authorization=False,
        projection_verified=True,
    )
    assert writer.reconcile_symbol_risk_configuration_leases(
        pool_id=str(pool_id), epoch_id=str(epoch_id),
        signed_readback_at=signed_readback_at,
    ) == {"candidates": 1, "released": 1}
    restarted_writer = coordinator_repository.AccountingRepository(
        connection, revision="lease-repository-restart",
    )
    assert restarted_writer.reconcile_symbol_risk_configuration_leases(
        pool_id=str(pool_id), epoch_id=str(epoch_id),
        signed_readback_at=signed_readback_at,
    ) == {"candidates": 0, "released": 0}
    with connection.cursor() as cursor:
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,confirmed_at FROM symbol_risk_configuration_leases "
            "WHERE lease_id=%s", (lease["lease_id"],),
        )
        state, confirmed_at = cursor.fetchone()
        assert state == "RELEASED"
        assert confirmed_at == signed_readback_at


def test_live_coordinator_sweeps_held_and_mutating_expiry_before_durable_recovery(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    pool_key = f"lease-expiry-sweep-{uuid.uuid4().hex[:8]}"
    leases = {}
    reservations = {}
    instruments = {
        "held": "AVAXUSDT-PERP.BINANCE",
        "mutating": "LINKUSDT-PERP.BINANCE",
    }
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        initial_at = datetime.now(timezone.utc)
        initial_text = initial_at.isoformat()
        initial = _snapshot(
            cursor, pool_id, epoch_id, "lease-expiry-initial", wallet="500",
            fetched_at=initial_text,
        )
        _reconcile(
            cursor, epoch_id, initial, expected="500", observed="500",
            source_fresh_at=initial_text,
        )
        for label, instrument in instruments.items():
            cursor.execute("SET ROLE strategy_user")
            _entry_intent(
                cursor, pool_key, f"lease-expiry-{label}",
                f"lease-expiry-{label}-client", instrument,
                notional="100", leverage="10",
            )
            cursor.execute(
                "SELECT public.reserve_strategy_capital("
                "%s,'S3',%s,%s,'LONG','ENTRY_INCREASE','BUY',"
                "clock_timestamp()+interval '5 minutes')",
                (pool_key, f"lease-expiry-{label}", instrument),
            )
            reservations[label] = cursor.fetchone()[0]
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3',%s,clock_timestamp()+interval '4 minutes')",
                (
                    reservations[label]["reservation_id"], pool_key, instrument,
                    f"runner-expiry-{label}",
                ),
            )
            leases[label] = cursor.fetchone()[0]
            if label == "mutating":
                assert _validate_symbol_mutation(
                    cursor, leases[label]["lease_id"], 1,
                    "runner-expiry-mutating", instrument,
                )["state"] == "MUTATING"
            cursor.execute("RESET ROLE")
        cursor.execute(
            "UPDATE symbol_risk_configuration_leases SET expires_at="
            "clock_timestamp()-interval '1 second' WHERE lease_id IN(%s,%s)",
            (leases["held"]["lease_id"], leases["mutating"]["lease_id"]),
        )
        cursor.execute("SET ROLE accounting_coordinator")

    restarted = coordinator_repository.AccountingRepository(
        connection, revision="lease-expiry-restart",
    )
    assert restarted.sweep_expired_symbol_risk_configuration_leases(
        pool_key=pool_key,
    ) == 2
    assert restarted.sweep_expired_symbol_risk_configuration_leases(
        pool_key=pool_key,
    ) == 0
    with connection.cursor() as cursor:
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT state,count(*) FROM symbol_risk_configuration_leases "
            "WHERE lease_id IN(%s,%s) GROUP BY state",
            (leases["held"]["lease_id"], leases["mutating"]["lease_id"]),
        )
        assert cursor.fetchall() == [("RECOVERY_REQUIRED", 2)]
        fabricated_at = datetime.now(timezone.utc)
        cursor.execute("SET ROLE accounting_manager")
        for label, lease in leases.items():
            with pytest.raises(Exception, match="durable signed readback"):
                cursor.execute(
                    "SELECT public.recover_symbol_risk_configuration("
                    "%s,1,%s,'restart recovery')",
                    (lease["lease_id"], fabricated_at),
                )
        cursor.execute("RESET ROLE")

        signed_at = datetime.now(timezone.utc) + timedelta(milliseconds=500)
        signed_text = signed_at.isoformat()
        snapshot = _snapshot(
            cursor, pool_id, epoch_id, "lease-expiry-recovery", wallet="500",
            fetched_at=signed_text,
            raw_payload={
                "open_orders": [],
                "positions": [
                    {
                        "symbol": "AVAXUSDT", "position_side": "LONG",
                        "quantity": "0", "leverage": "10",
                        "margin_mode": "ISOLATED",
                    },
                    {
                        "symbol": "LINKUSDT", "position_side": "LONG",
                        "quantity": "0", "leverage": "10",
                        "margin_mode": "ISOLATED",
                    },
                ],
            },
        )
        _reconcile(
            cursor, epoch_id, snapshot, expected="500", observed="500",
            source_fresh_at=signed_text,
        )
        for label, lease in leases.items():
            cursor.execute(
                "SELECT public._symbol_risk_configuration_release_proof(%s,%s)",
                (lease["lease_id"], signed_at),
            )
            proof = cursor.fetchone()[0]
            assert proof["release_ready"] is True, proof
            cursor.execute(
                "SELECT r.state,r.held_quantity,r.committed_quantity,"
                "r.client_order_id,r.venue_order_id,c.active,c.lifecycle_state,"
                "c.pool_key=r.pool_key,c.epoch_id=r.epoch_id,"
                "c.strategy_id=r.strategy_id,upper(c.instrument_id)=upper(r.instrument_id) "
                "FROM capital_reservations r JOIN strategy_instrument_claims c "
                "ON c.reservation_id=r.reservation_id WHERE r.lease_id=%s",
                (lease["lease_id"],),
            )
            recovery_evidence = cursor.fetchone()
            assert recovery_evidence == (
                "HELD", Decimal("10"), Decimal("0"),
                f"lease-expiry-{label}-client", None,
                True, "PROVISIONAL", True, True, True, True,
            ), recovery_evidence
        cursor.execute("SET ROLE accounting_manager")
        for label, lease in leases.items():
            recovery_reason = f"restart recovery {label}"
            invalid_recovery_reasons = (
                "\t",
                "\n",
                f" {recovery_reason}",
                f"{recovery_reason}\t",
                "x" * 257,
            )
            for invalid_reason in invalid_recovery_reasons:
                with pytest.raises(Exception, match="durable signed readback"):
                    cursor.execute(
                        "SELECT public.recover_symbol_risk_configuration("
                        "%s,1,%s,%s)",
                        (lease["lease_id"], signed_at, invalid_reason),
                    )
            cursor.execute(
                "SELECT public.recover_symbol_risk_configuration("
                "%s,1,%s,%s)",
                (lease["lease_id"], signed_at, recovery_reason),
            )
            recovered = cursor.fetchone()[0]
            assert recovered["state"] == "RELEASED"
            assert recovered["replayed"] is False
            cursor.execute(
                "SELECT public.recover_symbol_risk_configuration("
                "%s,1,%s,%s)",
                (lease["lease_id"], signed_at, recovery_reason),
            )
            replay = cursor.fetchone()[0]
            assert replay["state"] == "RELEASED"
            assert replay["replayed"] is True
            for conflicting_reason in (
                f"{recovery_reason} conflict", None, "   ",
            ):
                with pytest.raises(Exception, match="replay conflicts"):
                    cursor.execute(
                        "SELECT public.recover_symbol_risk_configuration("
                        "%s,1,%s,%s)",
                        (lease["lease_id"], signed_at, conflicting_reason),
                    )
            cursor.execute("RESET ROLE")
            for invalid_reason in invalid_recovery_reasons:
                with pytest.raises(
                    Exception, match="ck_symbol_risk_leases_recovery_reason",
                ):
                    cursor.execute(
                        "UPDATE symbol_risk_configuration_leases "
                        "SET recovery_reason=%s WHERE lease_id=%s",
                        (invalid_reason, lease["lease_id"]),
                    )
            cursor.execute(
                "SELECT mutation_kind,recovery_reason "
                "FROM symbol_risk_configuration_leases "
                "WHERE lease_id=%s",
                (lease["lease_id"],),
            )
            assert cursor.fetchone() == (
                "LEVERAGE" if label == "mutating" else None,
                recovery_reason,
            )
            cursor.execute("SET ROLE strategy_user")
            cursor.execute(
                "SELECT public.authorize_symbol_risk_configuration("
                "%s,%s,%s,'S3',%s,clock_timestamp()+interval '4 minutes')",
                (
                    reservations[label]["reservation_id"], pool_key,
                    instruments[label], f"runner-next-{label}",
                ),
            )
            next_generation = cursor.fetchone()[0]
            assert next_generation["fencing_generation"] == 2
            assert next_generation["state"] == "HELD"
            cursor.execute("RESET ROLE")
            cursor.execute("SET ROLE accounting_manager")
        cursor.execute("RESET ROLE")
