"""Phase-1 contracts for the read-only Binance observation coordinator."""
from __future__ import annotations

import importlib.util
import json
import select
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from nui.sdk import venue_binance
from nui.sdk.accounting_types import (
    FuturesAccountObservation, FuturesFundingRateEvent, FuturesIncomeEvent,
    SignedFuturesPositionEvidence, SignedOpenOrderEvidence,
)
from nui.sdk.accounting_types import (
    BinanceCashflowEvent, SpotAccountObservation, SpotAssetBalance, SpotTradeEvent,
)
from tests.accounting.test_011_accounting_observation import accounting_pg  # noqa: F401


ROOT = Path(__file__).resolve().parents[2]
COORDINATOR = ROOT / "ops" / "accounting-coordinator"


def _load(name: str):
    sys.path.insert(0, str(COORDINATOR))
    try:
        spec = importlib.util.spec_from_file_location(name, COORDINATOR / f"{name}.py")
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(COORDINATOR))


repository = _load("repository")
main = _load("main")


class Cursor:
    def __init__(self, conn):
        self.conn = conn
        self.row = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql, params=()):
        self.conn.calls.append((" ".join(sql.split()), params))
        if self.conn.next_rows:
            self.row = self.conn.next_rows.pop(0)
        elif "RETURNING raw_payload_hash" in sql:
            self.row = (params[11],)
        else:
            self.row = None

    def fetchone(self):
        return self.row


class Connection:
    def __init__(self, rows=()):
        self.calls = []
        self.next_rows = list(rows)
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return Cursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        if exc_type:
            self.rollback()
        else:
            self.commit()
        return False


def _account(**changes):
    base = FuturesAccountObservation(
        source="binance_fapi_v2_account",
        asset="USDT",
        wallet_balance=Decimal("123.000000000000000001"),
        total_margin_balance=Decimal("124.000000000000000002"),
        total_unrealized_profit=Decimal("1.000000000000000001"),
        available_balance=Decimal("120.000000000000000001"),
        account_mode="single_asset",
        position_mode="one_way",
        single_asset_eligible=True,
        source_event_time_ms=1_700_000_000_000,
        fetched_at_ms=1_700_000_000_500,
        raw_payload_hash="account-hash",
    )
    return replace(base, **changes)


def _identity(*, account_uid=123456789, fetched_at_ms=1_700_000_000_500):
    return SpotAccountObservation(
        account_uid=account_uid,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("0"), usdt_locked=Decimal("0"), inventory=(),
        source_event_time_ms=fetched_at_ms - 100,
        fetched_at_ms=fetched_at_ms, raw_payload_hash="identity-hash",
    )


def _income(identity="binance_futures_income:acct:REALIZED_PNL:7"):
    return FuturesIncomeEvent(
        source="binance_fapi_v1_income",
        account_namespace="acct",
        income_type="REALIZED_PNL",
        asset="USDT",
        symbol="BTCUSDT",
        venue_transaction_id="7",
        venue_identity=identity,
        event_time_ms=1_700_000_000_100,
        fetched_at_ms=1_700_000_000_600,
        amount=Decimal("0.123456789012345678"),
        raw_payload_hash="income-hash",
    )


def test_advisory_key_is_stable_signed_64_bit_and_namespaced():
    a = repository.stable_advisory_lock_key("binance:futures:acct:USDT")
    b = repository.stable_advisory_lock_key("binance:futures:acct:USDT")
    c = repository.stable_advisory_lock_key("binance:futures:other:USDT")
    assert a == b != c
    assert -(2**63) <= a < 2**63


def test_leader_election_uses_session_lock_and_follower_is_passive():
    leader_conn = Connection(rows=[(True,)])
    follower_conn = Connection(rows=[(False,)])
    leader = repository.AccountingRepository(leader_conn, revision="abc")
    follower = repository.AccountingRepository(follower_conn, revision="abc")
    assert leader.try_acquire_leader("pool") is True
    assert follower.try_acquire_leader("pool") is False
    assert "pg_try_advisory_lock" in leader_conn.calls[0][0]
    assert leader_conn.commits == follower_conn.commits == 0


def test_live_postgres_single_writer_restart_transaction_and_notification(accounting_pg):  # noqa: F811
    psycopg2 = pytest.importorskip("psycopg2")
    _, admin_conn = accounting_pg
    params = admin_conn.get_dsn_parameters()

    def connect(*, autocommit=False):
        conn = psycopg2.connect(
            host=params["host"], port=params["port"], dbname=params["dbname"],
            user=params["user"], password="accounting-schema-gate",
        )
        conn.autocommit = autocommit
        return conn

    leader_conn = connect()
    follower_conn = connect()
    successor_conn = connect()
    writer_conn = connect()
    listener_conn = connect(autocommit=True)
    try:
        leader = repository.AccountingRepository(leader_conn, revision="live-test")
        follower = repository.AccountingRepository(follower_conn, revision="live-test")
        successor = repository.AccountingRepository(successor_conn, revision="live-test")
        assert leader.try_acquire_leader("live-pool") is True
        assert follower.try_acquire_leader("live-pool") is False
        leader_conn.close()  # process restart/crash releases the session lock
        assert successor.try_acquire_leader("live-pool") is True
        successor.release_leader()

        writer = repository.AccountingRepository(writer_conn, revision="live-revision")
        with writer_conn.cursor() as cur:
            cur.execute("SET ROLE accounting_coordinator")
            cur.execute(
                "SELECT public.initialize_accounting_risk_timezone('UTC')"
            )
            pool_id = writer.ensure_pool(
                pool_key="live-pool", account_namespace="acct", observation=_account(),
                account_uid=123456789,
            )
        epoch = writer.ensure_approved_epoch(pool_id)
        epoch_id = epoch.id
        assert epoch.cutoff_at == repository.APPROVED_RECONSTRUCTION_CUTOFF
        assert epoch.state == "RECONSTRUCTING"

        writer.persist_account_snapshot(
            pool_id, epoch_id, _account(), freshness_state="FRESH"
        )
        later = replace(
            _income("binance_futures_income:acct:REALIZED_PNL:8"),
            event_time_ms=1_700_000_000_200,
            fetched_at_ms=1_700_000_000_800,
            raw_payload_hash="later-hash",
        )
        older = replace(
            _income("binance_futures_income:acct:REALIZED_PNL:7"),
            event_time_ms=1_700_000_000_100,
            fetched_at_ms=1_700_000_000_900,
            raw_payload_hash="older-hash",
        )
        boundary = datetime(2026, 10, 26, tzinfo=timezone.utc)
        writer.persist_income_batch(
            pool_id=pool_id, epoch_id=epoch_id, events=[later, later],
            overlap_boundary=boundary, covered_through=boundary,
        )
        writer.persist_income_batch(
            pool_id=pool_id, epoch_id=epoch_id, events=[older],
            overlap_boundary=boundary, covered_through=boundary,
        )
        resumed = writer.ensure_approved_epoch(pool_id)
        assert resumed.id == epoch_id and resumed.state == "RECONSTRUCTING"
        with writer_conn.cursor() as cur:
            cur.execute(
                """
                SELECT cursor_event_time, cursor_venue_identity,
                       coordinator_revision
                  FROM accounting_ingestion_watermarks
                 WHERE pool_id=%s AND source_endpoint=%s
                """,
                (pool_id, repository.INCOME_SOURCE),
            )
            watermark_before_conflict = cur.fetchone()
            cur.execute(
                """
                SELECT count(*), min(source_endpoint), max(fetched_at),
                       min(amount)::text
                  FROM venue_account_events WHERE pool_id=%s
                """,
                (pool_id,),
            )
            event_evidence = cur.fetchone()
            cur.execute(
                """
                SELECT source_endpoint, fetched_at, coordinator_revision,
                       freshness_state
                  FROM venue_account_snapshots WHERE pool_id=%s
                """,
                (pool_id,),
            )
            snapshot_evidence = cur.fetchone()
            cur.execute(
                """
                SELECT state, tie_out_evidence->>'income_covered_through'
                  FROM accounting_epochs WHERE id=%s
                """,
                (epoch_id,),
            )
            epoch_evidence = cur.fetchone()
        assert watermark_before_conflict == (
            boundary,
            later.venue_identity,
            "live-revision",
        )
        assert event_evidence[0] == 2
        assert event_evidence[1] == repository.INCOME_SOURCE
        assert event_evidence[2] == datetime.fromtimestamp(
            older.fetched_at_ms / 1000, tz=timezone.utc
        )
        assert event_evidence[3] == str(older.amount)
        assert snapshot_evidence == (
            _account().source,
            datetime.fromtimestamp(_account().fetched_at_ms / 1000, tz=timezone.utc),
            "live-revision",
            "FRESH",
        )
        assert epoch_evidence == ("RECONSTRUCTING", None)

        conflicting = replace(later, raw_payload_hash="conflicting-hash")
        with pytest.raises(RuntimeError, match="conflicting persisted income payload"):
            writer.persist_income_batch(
                pool_id=pool_id, epoch_id=epoch_id, events=[conflicting],
                overlap_boundary=boundary, covered_through=boundary,
            )
        with writer_conn.cursor() as cur:
            cur.execute(
                """
                SELECT cursor_event_time, cursor_venue_identity,
                       coordinator_revision
                  FROM accounting_ingestion_watermarks
                 WHERE pool_id=%s AND source_endpoint=%s
                """,
                (pool_id, repository.INCOME_SOURCE),
            )
            assert cur.fetchone() == watermark_before_conflict

        with listener_conn.cursor() as cur:
            cur.execute("LISTEN nautilus_events")
        writer.publish_component_state(
            state="RUNNING", pool_id=pool_id, epoch_id=epoch_id
        )
        assert select.select([listener_conn], [], [], 2.0)[0]
        listener_conn.poll()
        notifications = list(listener_conn.notifies)
        assert len(notifications) == 1
        assert notifications[0].channel == "nautilus_events"
        assert '"type":"COMPONENT_STATE"' in notifications[0].payload
        with admin_conn.cursor() as cur:
            cur.execute(
                """
                SELECT count(*) FROM events
                 WHERE category='component_state'
                   AND payload->>'component_id'='accounting-coordinator'
                """
            )
            assert cur.fetchone()[0] == 1
    finally:
        for conn in (
            leader_conn, follower_conn, successor_conn, writer_conn, listener_conn
        ):
            conn.close()


def test_income_dedup_and_watermark_are_one_transaction_and_exact_decimal():
    conn = Connection()
    repo = repository.AccountingRepository(conn, revision="abc")
    duplicate = _income()
    repo.persist_income_batch(
        pool_id="pool-id",
        epoch_id="epoch-id",
        events=[duplicate, duplicate],
        overlap_boundary=datetime(2026, 10, 26, tzinfo=timezone.utc),
        covered_through=datetime(2026, 10, 26, 0, 1, tzinfo=timezone.utc),
    )
    event_calls = [c for c in conn.calls if "INSERT INTO public.venue_account_events" in c[0]]
    watermark_calls = [
        c for c in conn.calls
        if "advance_accounting_ingestion_watermark" in c[0]
    ]
    assert len(event_calls) == 1
    assert event_calls[0][1][9] == Decimal("0.123456789012345678")
    assert "ON CONFLICT" in event_calls[0][0]
    assert len(watermark_calls) == 1
    assert conn.commits == 1


def test_empty_income_interval_advances_coverage_without_event_identity():
    conn = Connection()
    repo = repository.AccountingRepository(conn, revision="abc")
    covered_through = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)
    repo.persist_income_batch(
        pool_id="pool-id",
        epoch_id="epoch-id",
        events=[],
        overlap_boundary=datetime(2026, 10, 22, 19, 11, 53, tzinfo=timezone.utc),
        covered_through=covered_through,
    )
    _, params = next(
        call for call in conn.calls
        if "advance_accounting_ingestion_watermark" in call[0]
    )
    assert params == (
        "pool-id",
        "epoch-id",
        repository.INCOME_SOURCE,
        covered_through,
        datetime(2026, 10, 22, 19, 11, 53, tzinfo=timezone.utc),
        "abc",
    )


def test_failed_event_insert_rolls_back_without_advancing_watermark():
    class FailingCursor(Cursor):
        def execute(self, sql, params=()):
            super().execute(sql, params)
            if "venue_account_events" in sql:
                raise RuntimeError("insert failed")

    class FailingConnection(Connection):
        def cursor(self):
            return FailingCursor(self)

    conn = FailingConnection()
    repo = repository.AccountingRepository(conn, revision="abc")
    with pytest.raises(RuntimeError, match="insert failed"):
        repo.persist_income_batch(
            pool_id="pool-id", epoch_id="epoch-id", events=[_income()],
            overlap_boundary=datetime.now(timezone.utc),
            covered_through=datetime.now(timezone.utc),
        )
    assert not any(
        "advance_accounting_ingestion_watermark" in sql for sql, _ in conn.calls
    )
    assert conn.commits == 0 and conn.rollbacks == 1


def test_persisted_identity_with_different_payload_fails_before_watermark():
    conn = Connection(rows=[None, ("different-hash",)])
    repo = repository.AccountingRepository(conn, revision="abc")
    with pytest.raises(RuntimeError, match="conflicting persisted income payload"):
        repo.persist_income_batch(
            pool_id="pool-id", epoch_id="epoch-id", events=[_income()],
            overlap_boundary=datetime.now(timezone.utc),
            covered_through=datetime.now(timezone.utc),
        )
    assert not any(
        "advance_accounting_ingestion_watermark" in sql for sql, _ in conn.calls
    )
    assert conn.rollbacks == 1


def test_persisted_income_identity_is_scoped_to_the_accounting_epoch():
    conn = Connection(rows=[None, ("income-hash",)])
    repo = repository.AccountingRepository(conn, revision="abc")
    repo.persist_income_batch(
        pool_id="pool-id", epoch_id="new-epoch", events=[_income()],
        overlap_boundary=datetime.now(timezone.utc),
        covered_through=datetime.now(timezone.utc),
    )

    insert_sql, _ = next(
        call for call in conn.calls
        if "INSERT INTO public.venue_account_events" in call[0]
    )
    assert (
        "ON CONFLICT (pool_id, epoch_id, source_endpoint, venue_identity)"
        in insert_sql
    )
    lookup_sql, lookup_params = next(
        call for call in conn.calls
        if call[0].startswith("SELECT raw_payload_hash")
    )
    assert "epoch_id=%s" in lookup_sql
    assert lookup_params == (
        "pool-id", "new-epoch", "binance_fapi_v1_income",
        "binance_futures_income:acct:REALIZED_PNL:7",
    )


def test_snapshot_persists_source_fetch_revision_and_invalid_mode():
    conn = Connection()
    repo = repository.AccountingRepository(conn, revision="revision-7")
    repo.persist_account_snapshot(
        "pool-id", None, _account(single_asset_eligible=False),
        freshness_state="INVALID_MODE",
    )
    sql, params = next(c for c in conn.calls if "venue_account_snapshots" in c[0])
    assert params[1] is None
    assert params[3] == datetime.fromtimestamp(1_700_000_000, tz=timezone.utc)
    assert params[4] == datetime.fromtimestamp(1_700_000_000.5, tz=timezone.utc)
    assert params[5] == "revision-7"
    assert params[9] == "INVALID_MODE"


def test_snapshot_persists_normalized_signed_order_position_and_inventory_evidence():
    conn = Connection()
    repo = repository.AccountingRepository(conn, revision="revision-evidence")
    repo.persist_account_snapshot(
        "pool-id", "epoch-id", _account(
            open_orders=(SignedOpenOrderEvidence(
                symbol="BTCUSDT", client_order_id="client-1",
                venue_order_id="venue-1", side="BUY", position_side="LONG",
                status="NEW", original_quantity=Decimal("0.100000000000000001"),
                executed_quantity=Decimal("0.000000000000000001"),
            ),),
            positions=(SignedFuturesPositionEvidence(
                symbol="BTCUSDT", position_side="LONG",
                quantity=Decimal("0.099999999999999999"),
                leverage=Decimal("10"), margin_mode="ISOLATED",
            ),),
        ), freshness_state="FRESH",
    )
    _, futures_params = next(
        call for call in conn.calls if "venue_account_snapshots" in call[0]
    )
    futures_payload = json.loads(futures_params[17])
    assert futures_payload["open_orders"] == [{
        "client_order_id": "client-1", "close_position": False,
        "executed_quantity": "1E-18",
        "original_quantity": "0.100000000000000001", "position_side": "LONG",
        "side": "BUY", "status": "NEW", "symbol": "BTCUSDT",
        "venue_order_id": "venue-1",
    }]
    assert futures_payload["positions"] == [{
        "leverage": "10", "margin_mode": "ISOLATED", "position_side": "LONG",
        "quantity": "0.099999999999999999", "symbol": "BTCUSDT",
    }]

    spot_conn = Connection()
    spot_repo = repository.AccountingRepository(
        spot_conn, revision="revision-evidence",
    )
    spot_repo.persist_account_snapshot(
        "pool-id", "epoch-id", SpotAccountObservation(
            account_uid=7, source="binance_api_v3_account", asset="USDT",
            usdt_free=Decimal("90"), usdt_locked=Decimal("10"),
            inventory=(SpotAssetBalance(
                "BTC", Decimal("1.000000000000000001"), Decimal("0.25"),
            ),),
            source_event_time_ms=1_700_000_000_000,
            fetched_at_ms=1_700_000_000_500, raw_payload_hash="spot-hash",
            open_orders=(SignedOpenOrderEvidence(
                symbol="BTCUSDT", client_order_id="spot-client",
                venue_order_id="spot-venue", side="SELL", position_side="BOTH",
                status="NEW", original_quantity=Decimal("0.5"),
                executed_quantity=Decimal("0"),
            ),),
        ), freshness_state="FRESH",
    )
    _, spot_params = next(
        call for call in spot_conn.calls if "venue_account_snapshots" in call[0]
    )
    spot_payload = json.loads(spot_params[17])
    assert spot_payload["inventory"] == [{
        "asset": "BTC", "free": "1.000000000000000001", "locked": "0.25",
    }]
    assert "positions" not in spot_payload
    assert spot_payload["open_orders"][0]["close_position"] is False


def test_repository_reconciles_reservations_only_through_protected_functions():
    reservation_id = "00000000-0000-0000-0000-000000000016"
    conn = Connection(rows=[
        ([{"reservation_id": reservation_id, "reflect": True, "finalize": True}],),
        ({"reservation_id": reservation_id, "reflected": True},),
        ({"reservation_id": reservation_id, "state": "RELEASED"},),
    ])
    repo = repository.AccountingRepository(conn, revision="revision-evidence")
    assert repo.reconcile_capital_reservations(
        pool_id="00000000-0000-0000-0000-000000000001",
        epoch_id="00000000-0000-0000-0000-000000000002",
    ) == {"candidates": 1, "reflected": 1, "finalized": 1}
    sql = " ".join(call[0] for call in conn.calls)
    assert "read_capital_reservation_reconciliation_candidates" in sql
    assert "reflect_strategy_reservation_from_reconciliation" in sql
    assert "finalize_strategy_reservation_terminal" in sql
    assert "FROM public.capital_reservations" not in sql
    assert "UPDATE public.capital_reservations" not in sql


def test_repository_releases_symbol_leases_only_through_protected_functions():
    lease_id = "00000000-0000-0000-0000-000000000116"
    signed_readback_at = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)
    conn = Connection(rows=[
        ([{"lease_id": lease_id, "fencing_generation": 7}],),
        ({
            "lease_id": lease_id, "fencing_generation": 7,
            "state": "RELEASED", "replayed": False,
        },),
    ])
    repo = repository.AccountingRepository(conn, revision="revision-evidence")

    assert repo.reconcile_symbol_risk_configuration_leases(
        pool_id="00000000-0000-0000-0000-000000000001",
        epoch_id="00000000-0000-0000-0000-000000000002",
        signed_readback_at=signed_readback_at,
    ) == {"candidates": 1, "released": 1}
    sql = " ".join(call[0] for call in conn.calls)
    assert "read_symbol_risk_configuration_release_candidates" in sql
    assert "release_symbol_risk_configuration" in sql
    assert "FROM public.symbol_risk_configuration_leases" not in sql
    assert "UPDATE public.symbol_risk_configuration_leases" not in sql


def test_repository_sweeps_expired_symbol_leases_only_through_protected_function():
    conn = Connection(rows=[(2,)])
    repo = repository.AccountingRepository(conn, revision="revision-evidence")

    assert repo.sweep_expired_symbol_risk_configuration_leases(
        pool_key="binance-futures-main",
    ) == 2
    sql = " ".join(call[0] for call in conn.calls)
    assert "expire_symbol_risk_configuration_leases" in sql
    assert "FROM public.symbol_risk_configuration_leases" not in sql
    assert "UPDATE public.symbol_risk_configuration_leases" not in sql


def test_ensure_pool_is_provisional_until_observation_cycle_commits():
    conn = Connection(rows=[("pool-id",)])
    repo = repository.AccountingRepository(conn, revision="revision-7")
    assert repo.ensure_pool(
        pool_key="pool", account_namespace="acct", observation=_account(),
        account_uid=123456789,
    ) == "pool-id"
    sql, params = next(c for c in conn.calls if "INSERT INTO public.accounting_pools" in c[0])
    assert params[5:] == ("RECONSTRUCTING", "observation cycle pending")
    assert conn.commits == 1


def test_legacy_namespace_identity_rebind_uses_only_protected_empty_pool_function():
    legacy = repository.hashlib.sha256(b"acct").hexdigest()
    expected = repository.accounting_account_fingerprint(account_uid=123456789)
    conn = Connection(rows=[
        None,
        ("pool-id", "BINANCE", legacy, "FUTURES", "USDT"),
        (True,),
    ])
    repo = repository.AccountingRepository(conn, revision="revision-uid")
    assert repo.ensure_pool(
        pool_key="pool", account_namespace="acct", observation=_account(),
        account_uid=123456789,
    ) == "pool-id"
    sql, params = next(
        call for call in conn.calls if "rebind_empty_accounting_pool_identity" in call[0]
    )
    assert params == ("pool", "acct", expected)


def test_v1_uid_identity_rebind_uses_only_protected_same_uid_function():
    legacy_v1 = repository.accounting_account_fingerprint_v1(
        account_uid=123456789,
    )
    expected_v2 = repository.accounting_account_fingerprint(
        account_uid=123456789,
    )
    conn = Connection(rows=[
        None,
        ("pool-id", "BINANCE", legacy_v1, "FUTURES", "USDT"),
        (True,),
    ])
    repo = repository.AccountingRepository(conn, revision="revision-environment-v2")

    assert repo.ensure_pool(
        pool_key="pool", account_namespace="rotated-key-label",
        observation=_account(), account_uid=123456789,
    ) == "pool-id"

    sql, params = next(
        call for call in conn.calls
        if "rebind_unbound_accounting_pool_identity" in call[0]
    )
    assert params == ("pool", 123456789, expected_v2)


def test_coordinator_rejects_same_uid_pool_from_different_binance_environment(
    monkeypatch,
):
    demo = repository.accounting_account_fingerprint(account_uid=123456789)
    monkeypatch.setenv("ACCOUNTING_BINANCE_MODE", "live")
    monkeypatch.setenv("STRATEGY_MODE", "live")
    monkeypatch.setenv("BINANCE_FAPI_BASE_URL", "https://fapi.binance.com")
    monkeypatch.setenv("BINANCE_SPOT_BASE_URL", "https://api.binance.com")
    conn = Connection(rows=[
        None,
        ("pool-id", "BINANCE", demo, "FUTURES", "USDT"),
    ])
    repo = repository.AccountingRepository(conn, revision="revision-environment")

    with pytest.raises(RuntimeError, match="identity does not match"):
        repo.ensure_pool(
            pool_key="pool", account_namespace="acct", observation=_account(),
            account_uid=123456789,
        )


def test_approved_epoch_creation_is_idempotent_reconstructing_and_has_no_baseline():
    cutoff = datetime(2026, 10, 22, 19, 11, 53, tzinfo=timezone.utc)
    conn = Connection(rows=[("epoch-id", cutoff, "RECONSTRUCTING")])
    repo = repository.AccountingRepository(conn, revision="revision-7")
    epoch = repo.ensure_approved_epoch("pool-id")
    assert epoch == repository.ActiveEpoch(
        id="epoch-id", cutoff_at=cutoff, state="RECONSTRUCTING"
    )
    sql, params = next(
        call for call in conn.calls
        if "ensure_approved_accounting_epoch" in call[0]
    )
    assert params == ("pool-id",)
    assert not any(
        "INSERT INTO public.accounting_epochs" in statement
        or "UPDATE public.accounting_epochs" in statement
        for statement, _ in conn.calls
    )


def test_spot_epoch_creation_uses_only_protected_fixed_bootstrap():
    cutoff = repository.APPROVED_RECONSTRUCTION_CUTOFF
    conn = Connection(rows=[("spot-epoch", cutoff, "RECONSTRUCTING")])
    repo = repository.AccountingRepository(conn, revision="task-2.2")
    assert repo.ensure_spot_reconstruction_epoch("spot-pool") == (
        repository.ActiveEpoch(
            id="spot-epoch", cutoff_at=cutoff, state="RECONSTRUCTING",
        )
    )
    sql, params = conn.calls[0]
    assert "public.ensure_approved_spot_accounting_epoch" in sql
    assert params == ("spot-pool",)
    assert not any(
        "INSERT INTO public.accounting_epochs" in statement
        for statement, _ in conn.calls
    )


def test_repository_attaches_to_approved_active_epoch_even_when_pool_is_ineligible():
    cutoff = datetime(2026, 10, 22, 19, 11, 53, tzinfo=timezone.utc)
    tie_out = {
        "spot_opening_assets": {"BTC": "1.250000000000000001"},
        "spot_opening_costs": {"BTC": "50000.000000000000000001"},
        "spot_universe_complete": True,
        "spot_symbol_registry": [["BTCUSDT", "BTC", "USDT"]],
    }
    baseline_payload = {
        "inventory": [{
            "asset": "BTC", "free": "1.250000000000000001", "locked": "0",
        }],
    }
    conn = Connection(rows=[(
        "active-epoch", cutoff, "ACTIVE", Decimal("100"),
        tie_out, baseline_payload, "baseline-hash", "baseline-hash",
    )])
    repo = repository.AccountingRepository(conn, revision="task-2.2")
    epoch = repo.approved_active_epoch("pool-id", pool_kind="SPOT")
    assert epoch == repository.ActiveEpoch(
        id="active-epoch", cutoff_at=cutoff, state="ACTIVE",
        baseline_wallet=Decimal("100"),
        spot_opening_assets=(("BTC", Decimal("1.250000000000000001")),),
        spot_opening_costs=(("BTC", Decimal("50000.000000000000000001")),),
        spot_symbol_registry=(("BTCUSDT", "BTC", "USDT"),),
    )
    sql, params = conn.calls[0]
    assert "epoch.state='ACTIVE'" in sql
    assert "pool.eligibility_state='ELIGIBLE'" not in sql
    assert "reconciliation.status='HEALTHY'" in sql
    assert "reconciliation.source_snapshot_id=epoch.baseline_snapshot_id" not in sql
    assert "evidence.freshness_state='FRESH'" in sql
    assert "reconciliation.source_fresh_at=evidence.fetched_at" in sql
    assert params == ("pool-id", "SPOT")


def test_repository_rejects_active_epoch_for_different_signed_account_uid():
    cutoff = datetime(2026, 10, 22, 19, 11, 53, tzinfo=timezone.utc)
    conn = Connection(rows=[(
        "active-epoch", cutoff, "ACTIVE", Decimal("100"), {}, {},
        "baseline-hash", "baseline-hash", "uid-a",
    )])
    repo = repository.AccountingRepository(
        conn, revision="task-2.3", account_fingerprint="uid-b",
    )
    with pytest.raises(RuntimeError, match="signed Binance account UID"):
        repo.approved_active_epoch("pool-id", pool_kind="FUTURES")


def test_repository_loads_reset_spot_quantities_with_explicit_unknown_basis():
    cutoff = datetime(2026, 10, 28, tzinfo=timezone.utc)
    evidence = {
        "spot_opening_assets": {"BTC": "1.25"},
        "spot_opening_cost_basis": {
            "BTC": {"status": "UNKNOWN", "amount": None, "source": "SIGNED_QUANTITY_ONLY"},
        },
        "spot_universe_complete": True,
        "spot_symbol_registry": [
            ["BTCUSDT", "BTC", "USDT"],
            ["ETHUSDT", "ETH", "USDT"],
            ["USDCUSDT", "USDC", "USDT"],
        ],
        "spot_symbol_universe_provenance": {
            "endpoint": "/api/v3/exchangeInfo", "hash": "a" * 64,
            "coverage_required_through": "2026-10-28T00:00:00+00:00",
        },
    }
    payload = {
        "signed_balances": [
            {"asset": "USDT", "free": "100", "locked": "0", "total": "100"},
            {"asset": "BTC", "free": "1", "locked": "0.25", "total": "1.25"},
        ],
        "symbol_universe": {
            "coverage_symbols": ["BTCUSDT"],
        },
    }
    conn = Connection(rows=[(
        "active-epoch", cutoff, "ACTIVE", Decimal("100"), evidence, payload,
        "baseline-hash", "baseline-hash", "uid-a",
    )])
    repo = repository.AccountingRepository(
        conn, revision="task-2.3", account_fingerprint="uid-a",
    )
    epoch = repo.approved_active_epoch("pool-id", pool_kind="SPOT")
    assert epoch.spot_opening_assets == (("BTC", Decimal("1.25")),)
    assert epoch.spot_opening_costs == ()
    assert epoch.spot_unknown_basis_assets == ("BTC",)
    assert epoch.spot_symbol_registry == (("BTCUSDT", "BTC", "USDT"),)


def test_repository_advances_existing_spot_watermarks_per_source_and_symbol():
    conn = Connection()
    repo = repository.AccountingRepository(conn, revision="task-2.2")
    repo.advance_spot_watermarks(
        pool_id="pool-id",
        epoch_id="epoch-id",
        coverage={
            "binance_spot:deposits": (1_000, 2_000),
            "binance_spot:trades:ETHUSDT": (1_500, 2_000),
        },
    )
    statements = [
        (sql, params) for sql, params in conn.calls
        if "advance_accounting_ingestion_watermark" in sql
    ]
    assert len(statements) == 2
    assert {params[2] for _, params in statements} == {
        "binance_spot:deposits", "binance_spot:trades:ETHUSDT",
    }
    assert all(
        "SELECT * FROM public.advance_accounting_ingestion_watermark" in sql
        for sql, _ in statements
    )


def test_repository_loads_spot_watermarks_with_literal_like_wildcard():
    class FormattingCursor(Cursor):
        def execute(self, sql, params=()):
            # psycopg2 applies percent-style parameter formatting. A literal SQL
            # wildcard must therefore be escaped as ``%%`` in a parameterized
            # query or startup fails before the statement reaches PostgreSQL.
            self.conn.calls.append((" ".join((sql % params).split()), params))

        def fetchall(self):
            return [
                ("binance_spot:deposits", datetime(2026, 11, 19, tzinfo=timezone.utc)),
            ]

    class FormattingConnection(Connection):
        def cursor(self):
            return FormattingCursor(self)

    repo = repository.AccountingRepository(FormattingConnection(), revision="task-4.7")
    assert repo.spot_watermarks("pool-id", "epoch-id") == {
        "binance_spot:deposits": datetime(2026, 11, 19, tzinfo=timezone.utc),
    }


def test_repository_loads_spot_watermarked_symbols_with_literal_like_wildcard():
    class FormattingCursor(Cursor):
        def execute(self, sql, params=()):
            self.conn.calls.append((" ".join((sql % params).split()), params))

        def fetchall(self):
            return [("binance_spot:trades:BTCUSDT",)]

    class FormattingConnection(Connection):
        def cursor(self):
            return FormattingCursor(self)

    repo = repository.AccountingRepository(FormattingConnection(), revision="task-4.7")
    assert repo.spot_watermarked_symbols("pool-id", "epoch-id") == {"BTCUSDT"}


def test_repository_commits_complete_spot_raw_source_and_coverage_atomically():
    trade = SpotTradeEvent(
        source="binance_api_v3_my_trades", account_namespace="acct",
        symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT",
        trade_id="1", order_id="2", venue_identity="spot:acct:BTCUSDT:1",
        event_time_ms=2_000, fetched_at_ms=3_000,
        is_buyer=True, is_maker=False, quantity=Decimal("1"),
        quote_quantity=Decimal("10"), price=Decimal("10"),
        commission=Decimal("0"), commission_asset="BTC",
        raw_payload_hash="raw-source-hash",
    )
    conn = Connection(rows=[(7, "raw-source-hash")])
    repo = repository.AccountingRepository(conn, revision="task-2.2")
    ids = repo.persist_spot_batch(
        pool_id="pool-id", epoch_id="epoch-id", trades=(trade,),
        cashflows=(), journal_events=(),
        coverage={"binance_spot:trades:BTCUSDT": (1_000, 4_000)},
    )
    assert ids == {trade.venue_identity: 7}
    source_index = next(
        index for index, (sql, _) in enumerate(conn.calls)
        if "INSERT INTO public.venue_account_events" in sql
    )
    watermark_index = next(
        index for index, (sql, _) in enumerate(conn.calls)
        if "advance_accounting_ingestion_watermark" in sql
    )
    assert source_index < watermark_index
    assert conn.commits == 1


def test_repository_fails_closed_when_spot_opening_cost_evidence_is_missing():
    cutoff = datetime(2026, 10, 22, 19, 11, 53, tzinfo=timezone.utc)
    conn = Connection(rows=[(
        "active-epoch", cutoff, "ACTIVE", Decimal("100"),
        {"spot_opening_assets": {"BTC": "1"}},
        {"inventory": [{"asset": "BTC", "free": "1", "locked": "0"}]},
        "baseline-hash", "baseline-hash",
    )])
    repo = repository.AccountingRepository(conn, revision="task-2.2")
    with pytest.raises(RuntimeError, match="opening assets and costs"):
        repo.approved_active_epoch("pool-id", pool_kind="SPOT")


def test_repository_fails_closed_when_spot_reconstruction_universe_is_unproven():
    cutoff = datetime(2026, 10, 22, 19, 11, 53, tzinfo=timezone.utc)
    conn = Connection(rows=[(
        "active-epoch", cutoff, "ACTIVE", Decimal("100"),
        {
            "spot_opening_assets": {"BTC": "1"},
            "spot_opening_costs": {"BTC": "10"},
        },
        {"inventory": [{"asset": "BTC", "free": "1", "locked": "0"}]},
        "baseline-hash", "baseline-hash",
    )])
    repo = repository.AccountingRepository(conn, revision="task-2.2")
    with pytest.raises(RuntimeError, match="universe"):
        repo.approved_active_epoch("pool-id", pool_kind="SPOT")


def test_repository_loads_immutable_reconstructing_baseline_without_activation():
    cutoff = datetime(2026, 10, 22, 19, 11, 53, tzinfo=timezone.utc)
    conn = Connection(rows=[(
        "reconstructing-epoch", cutoff, "RECONSTRUCTING", Decimal("100"),
        {"method": "VENUE_INCOME_REPLAY"}, {"wallet": "100"},
        "baseline-hash", "baseline-hash",
    )])
    repo = repository.AccountingRepository(conn, revision="task-2.2")
    epoch = repo.reconstructing_epoch("pool-id", pool_kind="FUTURES")
    assert epoch is not None
    assert epoch.state == "RECONSTRUCTING"
    assert epoch.baseline_wallet == Decimal("100")
    sql, params = conn.calls[0]
    assert "epoch.state='RECONSTRUCTING'" in sql
    assert "epoch.baseline_snapshot_id IS NOT NULL" in sql
    assert params == (
        "pool-id", "FUTURES", repository.APPROVED_RECONSTRUCTION_CUTOFF,
    )


def test_repository_loads_fixed_reconstruction_before_baseline_exists():
    cutoff = repository.APPROVED_RECONSTRUCTION_CUTOFF
    conn = Connection(rows=[(
        "reconstructing-epoch", cutoff, "RECONSTRUCTING", None,
        None, None, None, None,
    )])
    repo = repository.AccountingRepository(conn, revision="task-2.2")
    epoch = repo.reconstructing_epoch("pool-id", pool_kind="SPOT")
    assert epoch == repository.ActiveEpoch(
        id="reconstructing-epoch", cutoff_at=cutoff,
        state="RECONSTRUCTING", baseline_wallet=None,
    )
    sql, _ = conn.calls[0]
    assert "LEFT JOIN public.venue_account_snapshots" in sql
    assert "epoch.baseline_wallet IS NULL" in sql


def test_component_state_persists_once_and_notifies_once():
    conn = Connection()
    repo = repository.AccountingRepository(conn, revision="abc")
    repo.publish_component_state(state="RUNNING", pool_id="pool", epoch_id="epoch")
    inserts = [c for c in conn.calls if "INSERT INTO public.events" in c[0]]
    notifies = [c for c in conn.calls if "pg_notify" in c[0]]
    assert len(inserts) == len(notifies) == 1
    assert inserts[0][1][0] == "component_state"
    assert notifies[0][1][0] == "nautilus_events"
    assert '"type":"COMPONENT_STATE"' in notifies[0][1][1]
    assert '"leader":true' in notifies[0][1][1]


class FakeRepository:
    def __init__(self, leader=True, watermark=None, epoch="same-epoch"):
        self.leader = leader
        self.watermark = watermark
        self.epoch = epoch
        self.calls = []

    def try_acquire_leader(self, pool_key):
        self.calls.append(("leader", pool_key))
        return self.leader

    def pool_id(self, pool_key):
        self.calls.append(("pool_id", pool_key))
        return "pool-id"

    def initialize_risk_timezone(self, requested_timezone):
        self.calls.append(("timezone", requested_timezone))
        return {
            "risk_timezone": requested_timezone,
            "previous_risk_timezone": requested_timezone,
            "changed": False,
            "warning": None,
        }

    def ensure_pool(self, *, pool_key, account_namespace, observation, account_uid=None):
        self.calls.append(("pool", observation.single_asset_eligible, account_uid))
        return "pool-id"

    def active_epoch(self, pool_id):
        self.calls.append(("epoch", pool_id))
        return self.epoch

    def materialize_futures_source_settlement_expiry(
        self, *, pool_id, epoch_id,
    ):
        self.calls.append(("settlement_expiry", pool_id, epoch_id))
        return None

    def ensure_approved_epoch(self, pool_id):
        self.calls.append(("ensure_epoch", pool_id))
        if isinstance(self.epoch, repository.ActiveEpoch):
            return self.epoch
        self.epoch = repository.ActiveEpoch(
            id="approved-epoch",
            cutoff_at=repository.APPROVED_RECONSTRUCTION_CUTOFF,
            state="RECONSTRUCTING",
        )
        return self.epoch

    def income_watermark(self, pool_id, _epoch_id):
        return self.watermark

    def persist_account_snapshot(
        self, pool_id, epoch_id, observation, *, freshness_state
    ):
        self.calls.append((
            "snapshot", epoch_id, observation.raw_payload_hash, freshness_state,
        ))

    def persist_income_batch(self, **kwargs):
        self.calls.append(("income", kwargs))
        self.watermark = kwargs["covered_through"]

    def mark_pool_state(self, pool_id, state, reason=None):
        self.calls.append(("state", state, reason))

    def publish_component_state(self, **kwargs):
        self.calls.append(("component", kwargs))


class LedgerFakeRepository(FakeRepository):
    def __init__(self):
        super().__init__(epoch=repository.ActiveEpoch(
            id="ledger-epoch",
            cutoff_at=repository.APPROVED_RECONSTRUCTION_CUTOFF,
            state="ACTIVE",
            baseline_wallet=Decimal("100"),
            spot_symbol_registry=(("BTCUSDT", "BTC", "USDT"),),
        ))
        self.journal = {}
        self.reconciliations = []
        self.spot_sources = {}
        self.income_sources = {}
        self.last_observation = None
        self.settlement_result = None
        self.materialized_expiry = None

    def approved_active_epoch(self, pool_id, *, pool_kind):
        self.calls.append(("approved_active_epoch", pool_id, pool_kind))
        return self.epoch

    def ensure_pool(self, **kwargs):
        observation = kwargs["observation"]
        if isinstance(observation, SpotAccountObservation):
            self.calls.append(("spot-pool", observation.asset))
            return "pool-id"
        return super().ensure_pool(**kwargs)

    def persist_account_snapshot(self, *args, **kwargs):
        super().persist_account_snapshot(*args, **kwargs)
        self.last_observation = args[2]
        return 41

    def persist_income_batch(self, **kwargs):
        super().persist_income_batch(**kwargs)
        for index, event in enumerate(kwargs["events"]):
            self.income_sources.setdefault(
                event.venue_identity,
                repository.PersistedIncomeSource(71 + index, event),
            )
        return {identity: source.source_event_id
                for identity, source in self.income_sources.items()}

    def load_income_sources(self, _epoch_id):
        return tuple(self.income_sources.values())

    def append_journal_event(self, *, epoch_id, source_event_id, event):
        self.calls.append(("append", epoch_id, source_event_id, event.idempotency_key))
        self.journal.setdefault(event.idempotency_key, event)
        return event.idempotency_key

    def load_journal_events(self, epoch_id):
        self.calls.append(("rebuild", epoch_id))
        return tuple(self.journal.values())

    def record_reconciliation(self, **kwargs):
        self.calls.append(("legacy_reconciliation", kwargs))
        self.reconciliations.append(kwargs)
        return "legacy-reconciliation-id"

    def record_spot_reconciliation(self, **kwargs):
        self.calls.append((
            "spot_reconciliation", kwargs["source_fresh_at"],
            kwargs["source_snapshot_id"],
        ))
        self.reconciliations.append(kwargs)
        return "spot-reconciliation-id"

    def record_futures_reconciliation_with_settlement(self, **kwargs):
        self.calls.append((
            "futures_reconciliation", kwargs["source_fresh_at"],
            kwargs["source_snapshot_id"], kwargs["income_covered_through"],
        ))
        if self.settlement_result is not None:
            result = self.settlement_result
        else:
            observation = self.last_observation
            expected = kwargs["projection_assertion"]
            observed = observation.wallet_balance
            difference = observed - expected
            expected_margin = expected + observation.total_unrealized_profit
            observed_margin = observation.total_margin_balance
            margin_difference = observed_margin - expected_margin
            contradiction = (
                observed_margin
                != observed + observation.total_unrealized_profit
                or difference != margin_difference
            )
            if contradiction:
                status = "BROKEN"
                reason = "signed margin evidence contradicts wallet state"
            elif difference == 0 and margin_difference == 0:
                status = "HEALTHY"
                reason = None
            else:
                status = "STALE"
                reason = "source settlement evidence pending"
            result = repository.FuturesSettlementResult(
                reconciliation_run_id="futures-reconciliation-id",
                effective_status=status,
                settlement_window_id=(
                    "settlement-window-id" if status != "HEALTHY" else None
                ),
                first_seen_at=(kwargs["source_fresh_at"] if status != "HEALTHY" else None),
                deadline_at=None,
                effective_expired=status == "BROKEN",
                block_reason=reason,
                entry_authorization_enabled=(
                    kwargs["requested_authorization"] and status == "HEALTHY"
                ),
                expected_amount=expected,
                observed_amount=observed,
                difference=difference,
                expected_margin=expected_margin,
                observed_margin=observed_margin,
                margin_difference=margin_difference,
                evidence_watermark=observation.raw_payload_hash,
            )
        self.reconciliations.append({
            **kwargs,
            "status": result.effective_status,
            "entry_authorization_enabled": result.entry_authorization_enabled,
            "expected_amount": result.expected_amount,
            "observed_amount": result.observed_amount,
            "evidence_watermark": result.evidence_watermark,
            "block_reason": result.block_reason,
            "reconciliation_run_id": result.reconciliation_run_id,
        })
        return result

    def materialize_futures_source_settlement_expiry(
        self, *, pool_id, epoch_id,
    ):
        self.calls.append(("settlement_expiry", pool_id, epoch_id))
        return self.materialized_expiry

    def reconcile_symbol_risk_configuration_leases(
        self, *, pool_id, epoch_id, signed_readback_at,
    ):
        self.calls.append((
            "symbol_leases", pool_id, epoch_id, signed_readback_at,
        ))
        return {"candidates": 0, "released": 0}

    def sweep_expired_symbol_risk_configuration_leases(self, *, pool_key):
        self.calls.append(("expired_symbol_leases", pool_key))
        return 0

    def reconcile_capital_reservations(self, *, pool_id, epoch_id):
        self.calls.append(("capital_reservations", pool_id, epoch_id))
        return {"candidates": 0, "reflected": 0, "finalized": 0}

    def spot_watermarks(self, _pool_id, _epoch_id):
        return {}

    def spot_symbol_candidates(self, _pool_id, _epoch_id):
        return ()

    def spot_watermarked_symbols(self, _pool_id, _epoch_id):
        return set()

    def advance_spot_watermarks(self, **_kwargs):
        return None

    def persist_spot_batch(self, **kwargs):
        for source in kwargs["trades"] + kwargs["cashflows"]:
            self.spot_sources.setdefault(source.venue_identity, source)
        return {
            identity: 100 + index
            for index, identity in enumerate(self.spot_sources)
        }

    def load_spot_sources(self, _epoch_id):
        return tuple(self.spot_sources.values())


def _futures_settlement_result(
    *, status: str, reason: str | None, authorization: bool = False,
    run_id: str = "db-futures-run",
) -> repository.FuturesSettlementResult:
    expected = Decimal("100")
    observed = Decimal("100") if status == "HEALTHY" else Decimal("101")
    difference = observed - expected
    return repository.FuturesSettlementResult(
        reconciliation_run_id=run_id,
        effective_status=status,
        settlement_window_id=None if status == "HEALTHY" else "window-id",
        first_seen_at=None,
        deadline_at=None,
        effective_expired=status == "BROKEN",
        block_reason=reason,
        entry_authorization_enabled=authorization,
        expected_amount=expected,
        observed_amount=observed,
        difference=difference,
        expected_margin=expected,
        observed_margin=observed,
        margin_difference=difference,
        evidence_watermark="account-hash",
    )


def test_passive_follower_makes_no_signed_reads():
    repo = FakeRepository(leader=False)
    signed_calls = []
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        fetch_account=lambda: signed_calls.append("account"),
        fetch_account_identity=lambda: signed_calls.append("identity"),
        fetch_income=lambda **_: signed_calls.append("income"),
        clock_ms=lambda: 1_700_000_001_000,
    )
    assert coordinator.run_once() == "follower"
    assert signed_calls == []


def test_leader_binds_risk_timezone_before_signed_reads_or_pool_creation(caplog):
    class PersistedDubaiRepository(FakeRepository):
        def initialize_risk_timezone(self, requested_timezone):
            self.calls.append(("timezone", requested_timezone))
            return {
                "risk_timezone": "Asia/Dubai",
                "previous_risk_timezone": "Asia/Dubai",
                "changed": False,
                "warning": "configured UTC differs from persisted Asia/Dubai",
            }

    repo = PersistedDubaiRepository()
    signed_calls = []
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        risk_timezone="UTC",
        fetch_account=lambda: signed_calls.append("account"),
        fetch_account_identity=lambda: signed_calls.append("identity"),
        fetch_income=lambda **_: signed_calls.append("income"),
        clock_ms=lambda: 1_700_000_001_000,
    )
    assert coordinator.run_once() == "stale"
    assert repo.calls[:2] == [("leader", "pool"), ("timezone", "UTC")]
    assert not any(call[0] == "pool" for call in repo.calls)
    assert signed_calls == ["account"]
    assert coordinator.risk_timezone == "Asia/Dubai"
    assert "differs from persisted" in caplog.text


def test_restart_resumes_epoch_and_overlaps_income_watermark():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    watermark_ms = cutoff_ms + 600_000
    clock_ms = cutoff_ms + 660_000
    watermark = datetime.fromtimestamp(watermark_ms / 1000, tz=timezone.utc)
    repo = FakeRepository(
        watermark=watermark,
        epoch=repository.ActiveEpoch(
            id="same-epoch",
            cutoff_at=repository.APPROVED_RECONSTRUCTION_CUTOFF,
            state="RECONSTRUCTING",
        ),
    )
    income_args = []
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        fetch_account=lambda: _account(
            source_event_time_ms=clock_ms - 1_000,
            fetched_at_ms=clock_ms - 500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=clock_ms - 400),
        fetch_income=lambda **kwargs: income_args.append(kwargs) or [_income()],
        clock_ms=lambda: clock_ms,
        income_overlap_ms=30_000,
    )
    assert coordinator.run_once() == "leader"
    assert ("ensure_epoch", "pool-id") in repo.calls
    assert income_args[0]["start_time_ms"] == watermark_ms - 30_000
    assert any(c[0] == "snapshot" and c[1] == "same-epoch" for c in repo.calls)
    assert (
        "state", "RECONSTRUCTING", "approved reconstruction incomplete"
    ) in repo.calls
    assert not any(c[0] == "reset" for c in repo.calls)


def test_shadow_ledger_cycle_is_reachable_replay_safe_and_records_snapshot_reconciliation():
    repo = LedgerFakeRepository()
    cutoff_ms = int(
        repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000
    )
    income = replace(
        _income(identity="ledger-income"), amount=Decimal("2"),
        event_time_ms=cutoff_ms + 1_000, fetched_at_ms=cutoff_ms + 2_000,
        raw_payload_hash="ledger-income-hash",
    )
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        fetch_account=lambda: _account(
            wallet_balance=Decimal("102"), total_margin_balance=Decimal("102"),
            total_unrealized_profit=Decimal("0"),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 9_600),
        fetch_income=lambda **_: [income],
        clock_ms=lambda: cutoff_ms + 10_000,
        stale_after_ms=1_000_000_000,
    )

    assert coordinator.run_once() == "leader"
    assert coordinator.run_once() == "leader"
    assert list(repo.journal) == ["venue:ledger-income"]
    assert repo.reconciliations[-1]["source_snapshot_id"] == 41
    assert repo.reconciliations[-1]["status"] == "HEALTHY"
    assert repo.reconciliations[-1]["entry_authorization_enabled"] is False
    assert repo.reconciliations[-1]["projection_verified"] is True
    assert len([
        call for call in repo.calls
        if call == ("capital_reservations", "pool-id", "ledger-epoch")
    ]) == 2
    signed_readback_at = datetime.fromtimestamp(
        (cutoff_ms + 9_500) / 1000, tz=timezone.utc,
    )
    assert len([
        call for call in repo.calls
        if call == (
            "symbol_leases", "pool-id", "ledger-epoch", signed_readback_at,
        )
    ]) == 2
    first_reconciliation = next(
        index for index, call in enumerate(repo.calls)
        if call[0] == "futures_reconciliation"
    )
    first_lease_release = next(
        index for index, call in enumerate(repo.calls)
        if call[0] == "symbol_leases"
    )
    first_reservation_reconciliation = next(
        index for index, call in enumerate(repo.calls)
        if call[0] == "capital_reservations"
    )
    first_expiry_sweep = next(
        index for index, call in enumerate(repo.calls)
        if call[0] == "expired_symbol_leases"
    )
    assert (
        first_reconciliation < first_expiry_sweep
        < first_lease_release < first_reservation_reconciliation
    )
    assert len([call for call in repo.calls if call[0] == "rebuild"]) == 4
    assert not any(call[0] == "ensure_epoch" for call in repo.calls)
    assert ("state", "ELIGIBLE", None) in repo.calls


def test_futures_materializes_expiry_before_account_io_and_preserves_reason():
    repo = LedgerFakeRepository()
    repo.materialized_expiry = repository.FuturesSettlementExpiryResult(
        reconciliation_run_id="expired-run",
        effective_status="BROKEN",
        settlement_window_id="expired-window",
        deadline_at=datetime(2026, 11, 20, 0, 0, tzinfo=timezone.utc),
        block_reason="source settlement deadline expired",
    )

    def unavailable_account():
        repo.calls.append(("external_account",))
        return None

    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        fetch_account=unavailable_account,
        fetch_account_identity=lambda: pytest.fail("identity read must not occur"),
        fetch_income=lambda **_: pytest.fail("income read must not occur"),
    )

    assert coordinator.run_once() == "stale"
    assert repo.calls.index(
        ("settlement_expiry", "pool-id", "ledger-epoch")
    ) < repo.calls.index(("external_account",))
    assert (
        "state", "INELIGIBLE", "source settlement deadline expired"
    ) in repo.calls
    assert repo.calls[-2][0] == "state"
    assert repo.calls[-2][1:] == (
        "INELIGIBLE", "source settlement deadline expired",
    )


def test_futures_materialized_expiry_survives_income_outage():
    repo = LedgerFakeRepository()
    repo.materialized_expiry = repository.FuturesSettlementExpiryResult(
        reconciliation_run_id="expired-run",
        effective_status="BROKEN",
        settlement_window_id="expired-window",
        deadline_at=datetime(2026, 11, 20, 0, 0, tzinfo=timezone.utc),
        block_reason="source settlement deadline expired",
    )
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        fetch_account=lambda: _account(
            wallet_balance=Decimal("100"), total_margin_balance=Decimal("100"),
            total_unrealized_profit=Decimal("0"),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 9_600),
        fetch_income=lambda **_: None,
        clock_ms=lambda: cutoff_ms + 10_000,
        stale_after_ms=1_000_000_000,
    )

    assert coordinator.run_once() == "stale"
    assert repo.calls[-2][0] == "state"
    assert repo.calls[-2][1:] == (
        "INELIGIBLE", "source settlement deadline expired",
    )
    assert repo.reconciliations == []


@pytest.mark.parametrize("outage", ("account", "income"))
def test_futures_pending_settlement_survives_source_outage(outage):
    repo = LedgerFakeRepository()
    repo.materialized_expiry = repository.FuturesSettlementExpiryResult(
        reconciliation_run_id=None,
        effective_status="STALE",
        settlement_window_id="pending-window",
        deadline_at=datetime(2026, 11, 20, 0, 3, tzinfo=timezone.utc),
        block_reason="source settlement evidence pending",
    )
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        fetch_account=(
            (lambda: None)
            if outage == "account"
            else lambda: _account(
                wallet_balance=Decimal("100"),
                total_margin_balance=Decimal("100"),
                total_unrealized_profit=Decimal("0"),
                source_event_time_ms=cutoff_ms + 9_000,
                fetched_at_ms=cutoff_ms + 9_500,
            )
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 9_600),
        fetch_income=lambda **_: None,
        clock_ms=lambda: cutoff_ms + 10_000,
        stale_after_ms=1_000_000_000,
    )

    assert coordinator.run_once() == "stale"
    states = [call for call in repo.calls if call[0] == "state"]
    assert states[-1] == (
        "state", "STALE", "source settlement evidence pending",
    )
    component = [call[1] for call in repo.calls if call[0] == "component"][-1]
    assert component["strategy_display_eligible"] is False
    assert component["strategy_display_block_reason"] == (
        "source settlement evidence pending"
    )
    assert repo.reconciliations == []


@pytest.mark.parametrize(
    ("status", "reason", "eligible"),
    (
        ("STALE", "source settlement evidence pending", False),
        ("BROKEN", "signed margin evidence contradicts wallet state", False),
        ("HEALTHY", None, True),
    ),
)
def test_futures_display_requires_healthy_settlement_and_attribution(
    status, reason, eligible,
):
    repo = LedgerFakeRepository()
    repo.settlement_result = _futures_settlement_result(
        status=status, reason=reason,
    )
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        strategy_accounting_mode="shadow",
        fetch_account=lambda: _account(
            wallet_balance=Decimal("100"), total_margin_balance=Decimal("100"),
            total_unrealized_profit=Decimal("0"),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 9_600),
        fetch_income=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
        stale_after_ms=1_000_000_000,
    )

    assert coordinator.run_once() == "leader"
    component = [call[1] for call in repo.calls if call[0] == "component"][-1]
    assert component["strategy_display_eligible"] is eligible
    assert component["strategy_display_block_reason"] == (
        None if eligible else reason
    )
    expected_pool_state = (
        "ELIGIBLE" if status == "HEALTHY"
        else "STALE" if status == "STALE"
        else "INELIGIBLE"
    )
    assert ("state", expected_pool_state, reason) in repo.calls
    assert repo.reconciliations[-1]["reconciliation_run_id"] == "db-futures-run"
    assert not any(call[0] == "legacy_reconciliation" for call in repo.calls)


def test_futures_display_requires_attribution_after_healthy_settlement(monkeypatch):
    class IncompleteAttribution:
        authoritative_display_eligible = False
        block_reason = "nonzero HOUSE/UNATTRIBUTED strategy economics"

    monkeypatch.setattr(
        main, "attribution_readiness", lambda _events: IncompleteAttribution(),
    )
    repo = LedgerFakeRepository()
    repo.settlement_result = _futures_settlement_result(
        status="HEALTHY", reason=None,
    )
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        strategy_accounting_mode="shadow",
        fetch_account=lambda: _account(
            wallet_balance=Decimal("100"), total_margin_balance=Decimal("100"),
            total_unrealized_profit=Decimal("0"),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 9_600),
        fetch_income=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
        stale_after_ms=1_000_000_000,
    )

    assert coordinator.run_once() == "leader"
    component = [call[1] for call in repo.calls if call[0] == "component"][-1]
    assert component["strategy_display_eligible"] is False
    assert component["strategy_display_block_reason"] == (
        "nonzero HOUSE/UNATTRIBUTED strategy economics"
    )


def test_futures_daily_baseline_uses_protected_settlement_run_id():
    class BaselineRepository(LedgerFakeRepository):
        def record_daily_baseline(self, **kwargs):
            self.calls.append(("daily_baseline", kwargs))

    repo = BaselineRepository()
    repo.settlement_result = _futures_settlement_result(
        status="HEALTHY", reason=None, run_id="authoritative-db-run",
    )
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        fetch_account=lambda: _account(
            wallet_balance=Decimal("100"), total_margin_balance=Decimal("100"),
            total_unrealized_profit=Decimal("0"),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 9_600),
        fetch_income=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
        stale_after_ms=1_000_000_000,
    )

    assert coordinator.run_once() == "leader"
    daily = [call[1] for call in repo.calls if call[0] == "daily_baseline"][-1]
    assert daily["reconciliation_run_id"] == "authoritative-db-run"


def test_spot_coordinator_uses_spot_reconciliation_wrapper():
    repo = LedgerFakeRepository()
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot-pool",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT", "TRADING"),),
        fetch_account=lambda: SpotAccountObservation(
            account_uid=123456789,
            source="binance_api_v3_account", asset="USDT",
            usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500,
            raw_payload_hash="spot-wrapper-snapshot",
        ),
        fetch_trades=lambda **_: [], fetch_deposits=lambda **_: [],
        fetch_withdrawals=lambda **_: [], fetch_transfers=lambda **_: [],
        clock_ms=lambda: cutoff_ms + 10_000,
    )

    assert coordinator.run_once() == "leader"
    assert any(call[0] == "spot_reconciliation" for call in repo.calls)
    assert not any(call[0] == "legacy_reconciliation" for call in repo.calls)


def test_captured_income_conflict_never_advances_accounting(monkeypatch):
    fixture_path = (
        ROOT
        / "docs/sys_docs/_forensics/accounting/nui-pnl-misattribution"
        / "2026-11-08-binance-income-identity/sanitized-conflicting-pair.json"
    )
    fixture = json.loads(fixture_path.read_text())
    rows = [row["payload"] for row in fixture["rows"]]
    cycle_end_ms = max(row["time"] for row in rows)
    monkeypatch.setattr(
        "nui.sdk.venue_binance._signed_get", lambda *args, **kwargs: rows
    )
    monkeypatch.setattr(
        "nui.sdk.venue_binance.time.time", lambda: (cycle_end_ms + 1) / 1000
    )

    repo = LedgerFakeRepository()
    coordinator = main.ObservationCoordinator(
        repository=repo,
        account_namespace="ntv3-demo-primary",
        pool_key="pool",
        ledger_mode="shadow",
        pool_kind="FUTURES",
        fetch_account=lambda: _account(
            source_event_time_ms=cycle_end_ms - 1_000,
            fetched_at_ms=cycle_end_ms,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cycle_end_ms),
        fetch_income=lambda **kwargs: venue_binance.fetch_futures_income_events(
            api_key="fixture-key",
            api_secret="fixture-secret",
            **kwargs,
        ),
        clock_ms=lambda: cycle_end_ms,
        stale_after_ms=1_000_000_000,
    )

    assert coordinator.run_once() == "stale"
    assert coordinator.run_once() == "stale"
    assert repo.watermark is None
    assert repo.income_sources == {}
    assert repo.journal == {}
    assert repo.reconciliations == []
    assert not any(call[0] in {"income", "append", "rebuild"} for call in repo.calls)
    assert [
        call for call in repo.calls
        if call == ("state", "STALE", "income observation unavailable")
    ] == [
        ("state", "STALE", "income observation unavailable"),
        ("state", "STALE", "income observation unavailable"),
    ]


def test_shadow_retries_durable_unresolved_funding_rate_after_overlap_window():
    class FundingRecoveryRepository(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.rates = []

        def load_unresolved_funding_rate_requests(self, epoch_id, *, limit):
            assert epoch_id == "ledger-epoch"
            assert 0 < limit <= main.MAX_FUNDING_RATE_BACKFILL_PER_CYCLE
            if self.rates:
                return ()
            return (("BTCUSDT", funding_time),)

        def persist_funding_rate_batch(self, *, pool_id, epoch_id, events):
            assert (pool_id, epoch_id) == ("pool-id", "ledger-epoch")
            self.rates.extend(events)

    repo = FundingRecoveryRepository()
    cutoff_ms = int(
        repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000
    )
    funding_time = cutoff_ms + 1_000
    funding = replace(
        _income(identity="durable-funding-income"),
        income_type="FUNDING_FEE", amount=Decimal("0"),
        event_time_ms=funding_time, fetched_at_ms=funding_time + 1,
        raw_payload_hash="durable-funding-hash",
    )
    rate = FuturesFundingRateEvent(
        source="binance_fapi_v1_funding_rate", symbol="BTCUSDT",
        venue_identity=f"binance_futures_funding_rate:BTCUSDT:{funding_time}",
        event_time_ms=funding_time, fetched_at_ms=funding_time + 700_000,
        funding_rate=Decimal("0.0001"), raw_payload_hash="rate-hash",
    )
    income_cycles = iter(([funding], []))
    rate_calls = []
    current_time = [funding_time + 600_000]

    def fetch_rates(**kwargs):
        rate_calls.append(kwargs)
        return None if len(rate_calls) == 1 else (rate,)

    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        strategy_accounting_mode="shadow",
        fetch_account=lambda: _account(
            wallet_balance=Decimal("100"), total_margin_balance=Decimal("100"),
            total_unrealized_profit=Decimal("0"),
            source_event_time_ms=current_time[0] - 1_000,
            fetched_at_ms=current_time[0] - 500,
        ),
        fetch_account_identity=lambda: _identity(
            fetched_at_ms=current_time[0] - 400,
        ),
        fetch_income=lambda **_: next(income_cycles),
        fetch_funding_rates=fetch_rates,
        clock_ms=lambda: current_time[0], stale_after_ms=1_000_000_000,
    )

    assert coordinator.run_once() == "leader"
    current_time[0] = funding_time + 1_200_000
    assert coordinator.run_once() == "leader"
    assert rate_calls == [
        {
            "symbol": "BTCUSDT", "start_time_ms": funding_time,
            "end_time_ms": funding_time,
        },
        {
            "symbol": "BTCUSDT", "start_time_ms": funding_time,
            "end_time_ms": funding_time,
        },
    ]
    assert repo.rates == [rate]


def test_funding_rate_backfill_persists_partial_success_before_rate_limit():
    funding_time = 1_800_000_000_000
    btc_rate = FuturesFundingRateEvent(
        source="binance_fapi_v1_funding_rate", symbol="BTCUSDT",
        venue_identity=f"binance_futures_funding_rate:BTCUSDT:{funding_time}",
        event_time_ms=funding_time, fetched_at_ms=funding_time + 1,
        funding_rate=Decimal("0.0001"), raw_payload_hash="btc-rate",
    )
    eth_rate = replace(
        btc_rate, symbol="ETHUSDT",
        venue_identity=f"binance_futures_funding_rate:ETHUSDT:{funding_time}",
        raw_payload_hash="eth-rate",
    )

    class Repo:
        def __init__(self): self.persisted = []
        def persist_funding_rate_batch(self, *, pool_id, epoch_id, events):
            assert (pool_id, epoch_id) == ("pool", "epoch")
            self.persisted.extend(events)

    calls = []

    def rate_limited_fetch(**kwargs):
        calls.append(kwargs["symbol"])
        if kwargs["symbol"] == "BTCUSDT":
            return (btc_rate,)
        raise main.BinanceRateLimitError(23)

    repo = Repo()
    with pytest.raises(main.BinanceRateLimitError):
        main._fetch_and_persist_funding_rate_backfill(
            repository=repo, pool_id="pool", epoch_id="epoch",
            requests=(("BTCUSDT", funding_time), ("ETHUSDT", funding_time)),
            fetch=rate_limited_fetch,
        )
    assert calls == ["BTCUSDT", "ETHUSDT"]
    assert repo.persisted == [btc_rate]

    main._fetch_and_persist_funding_rate_backfill(
        repository=repo, pool_id="pool", epoch_id="epoch",
        requests=(("ETHUSDT", funding_time),), fetch=lambda **_: (eth_rate,),
    )
    assert repo.persisted == [btc_rate, eth_rate]


def test_shadow_ledger_reconstructing_epoch_posts_without_authorizing():
    repo = LedgerFakeRepository()
    repo.epoch = repository.ActiveEpoch(
        id="reconstructing", cutoff_at=repository.APPROVED_RECONSTRUCTION_CUTOFF,
        state="RECONSTRUCTING", baseline_wallet=Decimal("100"),
    )
    repo.approved_active_epoch = lambda *_args, **_kwargs: None
    repo.reconstructing_epoch = lambda *_args, **_kwargs: repo.epoch
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    income = replace(
        _income(identity="reconstruction-income"), amount=Decimal("1"),
        event_time_ms=cutoff_ms + 1_000, fetched_at_ms=cutoff_ms + 2_000,
    )
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        fetch_account=lambda: _account(
            wallet_balance=Decimal("101"), total_margin_balance=Decimal("101"),
            total_unrealized_profit=Decimal("0"),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 9_600),
        fetch_income=lambda **_: [income], clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    assert ("ensure_epoch", "pool-id") not in repo.calls
    assert any(call[0] == "append" for call in repo.calls)
    assert repo.reconciliations[-1]["status"] == "HEALTHY"
    assert repo.reconciliations[-1]["entry_authorization_enabled"] is False


def test_shadow_reconstruction_without_baseline_posts_but_does_not_reconcile():
    repo = LedgerFakeRepository()
    repo.epoch = repository.ActiveEpoch(
        id="reconstructing-no-baseline",
        cutoff_at=repository.APPROVED_RECONSTRUCTION_CUTOFF,
        state="RECONSTRUCTING", baseline_wallet=None,
    )
    repo.approved_active_epoch = lambda *_args, **_kwargs: None
    repo.reconstructing_epoch = lambda *_args, **_kwargs: repo.epoch
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    income = replace(
        _income(identity="reconstruction-no-baseline-income"),
        amount=Decimal("1"), event_time_ms=cutoff_ms + 1_000,
        fetched_at_ms=cutoff_ms + 2_000,
    )
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        fetch_account=lambda: _account(
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 9_600),
        fetch_income=lambda **_: [income],
        clock_ms=lambda: cutoff_ms + 10_000,
    )

    assert coordinator.run_once() == "leader"
    assert list(repo.journal) == ["venue:reconstruction-no-baseline-income"]
    assert repo.reconciliations == []
    assert (
        "state", "RECONSTRUCTING", "immutable baseline evidence incomplete"
    ) in repo.calls


def test_active_coordinator_restart_continues_fresh_environment_reconstruction():
    repo = LedgerFakeRepository()
    cutoff = datetime(2026, 10, 28, 7, 0, tzinfo=timezone.utc)
    cutoff_ms = int(cutoff.timestamp() * 1000)
    repo.epoch = repository.ActiveEpoch(
        id="environment-bound-reconstruction", cutoff_at=cutoff,
        state="RECONSTRUCTING", baseline_wallet=None,
    )
    repo.approved_active_epoch = lambda *_args, **_kwargs: None
    repo.reconstructing_epoch = lambda *_args, **_kwargs: repo.epoch
    income = replace(
        _income(identity="post-environment-rebind"), amount=Decimal("1"),
        event_time_ms=cutoff_ms + 1_000, fetched_at_ms=cutoff_ms + 2_000,
    )
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="rotated-key", pool_key="pool",
        ledger_mode="active", pool_kind="FUTURES",
        fetch_account=lambda: _account(
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 9_600),
        fetch_income=lambda **_: [income], clock_ms=lambda: cutoff_ms + 10_000,
    )

    assert coordinator.run_once() == "leader"
    assert list(repo.journal) == ["venue:post-environment-rebind"]
    assert repo.reconciliations == []
    assert ("ensure_epoch", "pool-id") not in repo.calls
    assert (
        "state", "RECONSTRUCTING", "immutable baseline evidence incomplete"
    ) in repo.calls


def test_futures_restart_replays_durable_income_outside_current_overlap():
    repo = LedgerFakeRepository()
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    durable = replace(
        _income(identity="durable-before-overlap"), amount=Decimal("2"),
        event_time_ms=cutoff_ms + 1_000, fetched_at_ms=cutoff_ms + 2_000,
    )

    class Persisted:
        source_event_id = 88

        def __getattr__(self, name):
            return getattr(durable, name)

    repo.load_income_sources = lambda _epoch_id: (Persisted(),)
    repo.watermark = datetime.fromtimestamp(
        (cutoff_ms + 600_000) / 1000, tz=timezone.utc,
    )
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        fetch_account=lambda: _account(
            wallet_balance=Decimal("102"), total_margin_balance=Decimal("102"),
            total_unrealized_profit=Decimal("0"),
            source_event_time_ms=cutoff_ms + 659_000,
            fetched_at_ms=cutoff_ms + 659_500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 659_600),
        fetch_income=lambda **_: [],
        clock_ms=lambda: cutoff_ms + 660_000,
        income_overlap_ms=30_000, stale_after_ms=1_000_000,
    )

    assert coordinator.run_once() == "leader"
    assert ("append", "ledger-epoch", 88, "venue:durable-before-overlap") in repo.calls
    assert repo.reconciliations[-1]["status"] == "HEALTHY"


def test_spot_shadow_reconstruction_builds_evidence_but_never_authorizes():
    repo = LedgerFakeRepository()
    repo.epoch = repository.ActiveEpoch(
        id="spot-reconstructing",
        cutoff_at=repository.APPROVED_RECONSTRUCTION_CUTOFF,
        state="RECONSTRUCTING", baseline_wallet=Decimal("100"),
        spot_symbol_registry=(("BTCUSDT", "BTC", "USDT"),),
    )
    repo.approved_active_epoch = lambda *_args, **_kwargs: None
    repo.reconstructing_epoch = lambda *_args, **_kwargs: repo.epoch
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot-pool",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (
            ("BTCUSDT", "BTC", "USDT", "TRADING"),
        ),
        fetch_account=lambda: SpotAccountObservation(
            account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
            usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="spot-snapshot",
        ),
        fetch_trades=lambda **_: [], fetch_deposits=lambda **_: [],
        fetch_withdrawals=lambda **_: [], fetch_transfers=lambda **_: [],
        clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    assert repo.reconciliations[-1]["status"] == "HEALTHY"
    assert repo.reconciliations[-1]["entry_authorization_enabled"] is False


def test_spot_demo_cashflow_exception_advances_trade_coverage_without_fabricating_cashflow_watermarks():
    class CoverageRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.coverage = None

        def persist_spot_batch(self, **kwargs):
            self.coverage = dict(kwargs["coverage"])
            return super().persist_spot_batch(**kwargs)

    repo = CoverageRepo()
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot-pool",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (
            ("BTCUSDT", "BTC", "USDT", "TRADING"),
            ("ETHUSDT", "ETH", "USDT", "TRADING"),
            ("USDCUSDT", "USDC", "USDT", "TRADING"),
        ),
        fetch_account=lambda: SpotAccountObservation(
            account_uid=123456789,
            source="binance_api_v3_account", asset="USDT",
            usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="spot-snapshot",
        ),
        fetch_trades=lambda **_: [], fetch_deposits=lambda **_: None,
        fetch_withdrawals=lambda **_: None, fetch_transfers=lambda **_: None,
        allow_unavailable_demo_cashflows=True,
        clock_ms=lambda: cutoff_ms + 10_000,
    )

    assert coordinator.run_once() == "leader"
    assert set(repo.coverage) == {"binance_spot:trades:BTCUSDT"}
    assert repo.reconciliations[-1]["status"] == "BROKEN"
    assert repo.reconciliations[-1]["entry_authorization_enabled"] is False


def test_demo_cashflow_exception_flag_is_strict_and_demo_only(monkeypatch):
    monkeypatch.delenv("ACCOUNTING_DEMO_ALLOW_UNAVAILABLE_CASHFLOWS", raising=False)
    monkeypatch.setenv("ACCOUNTING_BINANCE_MODE", "demo")
    assert main._demo_cashflow_exception_enabled() is False

    monkeypatch.setenv("ACCOUNTING_DEMO_ALLOW_UNAVAILABLE_CASHFLOWS", "true")
    assert main._demo_cashflow_exception_enabled() is True

    monkeypatch.setenv("ACCOUNTING_BINANCE_MODE", "live")
    monkeypatch.setenv("STRATEGY_MODE", "live")
    monkeypatch.setenv("BINANCE_FAPI_BASE_URL", "https://fapi.binance.com")
    monkeypatch.setenv("BINANCE_SPOT_BASE_URL", "https://api.binance.com")
    with pytest.raises(RuntimeError, match="demo"):
        main._demo_cashflow_exception_enabled()

    monkeypatch.setenv("ACCOUNTING_BINANCE_MODE", "demo")
    monkeypatch.setenv("STRATEGY_MODE", "demo")
    monkeypatch.setenv("BINANCE_FAPI_BASE_URL", "https://demo-fapi.binance.com")
    monkeypatch.setenv("BINANCE_SPOT_BASE_URL", "https://demo-api.binance.com")
    monkeypatch.setenv("ACCOUNTING_DEMO_ALLOW_UNAVAILABLE_CASHFLOWS", "yes")
    with pytest.raises(RuntimeError, match="true or false"):
        main._demo_cashflow_exception_enabled()


def test_spot_shadow_bootstraps_null_baseline_and_posts_without_reconciling():
    class BootstrapRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.epoch = None

        def approved_active_epoch(self, *_args, **_kwargs):
            return None

        def ensure_spot_reconstruction_epoch(self, pool_id):
            self.calls.append(("ensure_spot_epoch", pool_id))
            self.epoch = repository.ActiveEpoch(
                id="spot-bootstrap",
                cutoff_at=repository.APPROVED_RECONSTRUCTION_CUTOFF,
                state="RECONSTRUCTING", baseline_wallet=None,
            )
            return self.epoch

    repo = BootstrapRepo()
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    trade = type("Trade", (), {
        "source": "binance_api_v3_my_trades",
        "venue_identity": "spot-bootstrap-buy", "venue_transaction_id": "1",
        "trade_id": "1", "symbol": "BTCUSDT", "base_asset": "BTC",
        "quote_asset": "USDT", "is_buyer": True,
        "quantity": Decimal("1"), "quote_quantity": Decimal("10"),
        "price": Decimal("10"), "commission": Decimal("0"),
        "commission_asset": "BTC", "event_time_ms": cutoff_ms + 1_000,
        "fetched_at_ms": cutoff_ms + 2_000,
        "raw_payload_hash": "spot-bootstrap-hash",
    })()
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot-pool",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (
            ("BTCUSDT", "BTC", "USDT", "TRADING"),
        ),
        fetch_account=lambda: SpotAccountObservation(
            account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
            usdt_free=Decimal("90"), usdt_locked=Decimal("0"),
            inventory=(SpotAssetBalance("BTC", Decimal("1"), Decimal("0")),),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500,
            raw_payload_hash="spot-bootstrap-snapshot",
        ),
        fetch_trades=lambda **_: [trade], fetch_deposits=lambda **_: [],
        fetch_withdrawals=lambda **_: [], fetch_transfers=lambda **_: [],
        clock_ms=lambda: cutoff_ms + 10_000,
    )

    assert coordinator.run_once() == "leader"
    assert ("ensure_spot_epoch", "pool-id") in repo.calls
    assert set(repo.journal) == {
        "venue:spot-bootstrap-buy:quote",
        "venue:spot-bootstrap-buy:base",
    }
    assert repo.reconciliations == []
    assert (
        "state", "RECONSTRUCTING", "immutable baseline evidence incomplete"
    ) in repo.calls


def test_spot_null_baseline_backfill_advances_complete_raw_coverage_and_rotates():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    end_ms = cutoff_ms + 10_000
    universe = (
        ("AETHBTC", "ETH", "BTC", "TRADING"),
        ("BNBUSDT", "BNB", "USDT", "TRADING"),
        ("BTCUSDT", "BTC", "USDT", "TRADING"),
        *((f"C0{i}USDT", f"C0{i}", "USDT", "TRADING") for i in range(8)),
    )
    historical_sell = SpotTradeEvent(
        source="binance_api_v3_my_trades", account_namespace="acct",
        symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT",
        trade_id="sell-1", order_id="order-sell-1",
        venue_identity="historical-btc-sell", event_time_ms=cutoff_ms + 1_000,
        fetched_at_ms=cutoff_ms + 2_000, is_buyer=False, is_maker=False,
        quantity=Decimal("1"), quote_quantity=Decimal("10"),
        price=Decimal("10"), commission=Decimal("0.1"),
        commission_asset="BNB", raw_payload_hash="historical-sell-raw",
        commission_quote_value=Decimal("3"),
        commission_valuation_time_ms=cutoff_ms + 1_000,
        commission_valuation_hash="bnb-usdt-valuation",
        commission_valuation_payload=({"p": "30"},),
    )
    unresolved_cross = SpotTradeEvent(
        source="binance_api_v3_my_trades", account_namespace="acct",
        symbol="AETHBTC", base_asset="ETH", quote_asset="BTC",
        trade_id="buy-1", order_id="order-buy-1",
        venue_identity="historical-eth-buy", event_time_ms=cutoff_ms + 1_500,
        fetched_at_ms=cutoff_ms + 2_500, is_buyer=True, is_maker=False,
        quantity=Decimal("1"), quote_quantity=Decimal("0.01"),
        price=Decimal("0.01"), commission=Decimal("0"),
        commission_asset="ETH", raw_payload_hash="historical-buy-raw",
    )
    valued_cross = replace(
        unresolved_cross, quote_usdt_value=Decimal("600"),
        quote_valuation_time_ms=unresolved_cross.event_time_ms,
        quote_valuation_hash="btc-usdt-valuation",
        quote_valuation_payload=({"p": "60000"},),
    )

    class BackfillRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.epoch = replace(
                self.epoch, state="RECONSTRUCTING", baseline_wallet=None,
                spot_opening_assets=(), spot_opening_costs=(),
                spot_symbol_registry=(),
            )
            self.watermarks = {}
            self.atomic_batches = []
            self.post_persist_advances = 0

        def approved_active_epoch(self, *_args, **_kwargs):
            return None

        def reconstructing_epoch(self, *_args, **_kwargs):
            return self.epoch

        def spot_watermarks(self, _pool_id, _epoch_id):
            return dict(self.watermarks)

        def persist_spot_batch(self, **kwargs):
            for trade in kwargs["trades"]:
                prior = self.spot_sources.get(trade.venue_identity)
                if prior is None or trade.quote_usdt_value is not None:
                    self.spot_sources[trade.venue_identity] = trade
            for source in kwargs["cashflows"]:
                self.spot_sources.setdefault(source.venue_identity, source)
            for endpoint, (_start, covered_through) in kwargs["coverage"].items():
                self.watermarks[endpoint] = datetime.fromtimestamp(
                    covered_through / 1000, tz=timezone.utc,
                )
            self.atomic_batches.append((
                tuple(source.venue_identity for source in kwargs["trades"]),
                frozenset(kwargs["coverage"]),
            ))
            return {
                identity: 900 + index
                for index, identity in enumerate(self.spot_sources)
            }

        def advance_spot_watermarks(self, **kwargs):
            self.post_persist_advances += 1
            for endpoint, (_start, covered_through) in kwargs["coverage"].items():
                self.watermarks[endpoint] = datetime.fromtimestamp(
                    covered_through / 1000, tz=timezone.utc,
                )

    repo = BackfillRepo()
    symbol_calls = []
    cross_calls = 0

    def fetch_trades(**kwargs):
        nonlocal cross_calls
        symbol = kwargs["symbol"]
        symbol_calls.append(symbol)
        if symbol == "BTCUSDT":
            return [historical_sell]
        if symbol == "AETHBTC":
            cross_calls += 1
            return [unresolved_cross if cross_calls == 1 else valued_cross]
        return []

    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("110"), usdt_locked=Decimal("0"),
        inventory=(
            SpotAssetBalance("BNB", Decimal("0.9"), Decimal("0")),
            SpotAssetBalance("ETH", Decimal("1"), Decimal("0")),
        ),
        source_event_time_ms=end_ms - 1_000,
        fetched_at_ms=end_ms - 500, raw_payload_hash="post-history-snapshot",
    )
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: universe, fetch_account=lambda: observation,
        fetch_trades=fetch_trades, fetch_deposits=lambda **_: [],
        fetch_withdrawals=lambda **_: [], fetch_transfers=lambda **_: [],
        clock_ms=lambda: end_ms,
    )

    assert coordinator.run_once() == "leader"
    assert set(repo.spot_sources) == {
        "historical-btc-sell", "historical-eth-buy",
    }
    assert "binance_spot:trades:BTCUSDT" in repo.watermarks
    assert "binance_spot:trades:AETHBTC" not in repo.watermarks
    assert repo.journal == {}
    assert repo.reconciliations == []
    assert ("state", "RECONSTRUCTING", "immutable baseline evidence incomplete") in repo.calls
    assert repo.post_persist_advances == 0

    first_cycle_calls = len(symbol_calls)
    assert coordinator.run_once() == "leader"
    assert "C07USDT" in symbol_calls[first_cycle_calls:]
    assert "binance_spot:trades:AETHBTC" in repo.watermarks
    assert len({key for key in repo.watermarks if ":trades:" in key}) == 11
    assert repo.journal == {}
    assert repo.reconciliations == []

    repo.epoch = replace(
        repo.epoch, baseline_wallet=Decimal("100"),
        spot_opening_assets=(("BNB", Decimal("1")), ("BTC", Decimal("1.01"))),
        spot_opening_costs=(("BNB", Decimal("2.5")), ("BTC", Decimal("595.9"))),
        spot_symbol_registry=tuple((s, b, q) for s, b, q, _ in universe),
    )
    assert coordinator.run_once() == "leader"
    assert repo.reconciliations[-1]["status"] == "HEALTHY"
    assert repo.reconciliations[-1]["entry_authorization_enabled"] is False
    journal_count = len(repo.journal)
    assert journal_count == 9
    assert coordinator.run_once() == "leader"
    assert len(repo.journal) == journal_count


def test_journal_reload_recovers_spot_parent_group_for_unlinked_children():
    source = (COORDINATOR / "repository.py").read_text()
    load_source = source[source.index("    def load_journal_events"):]
    assert "source_group.venue_identity" in load_source
    assert "source_group.raw_payload_hash" in load_source
    assert "pg_catalog.strpos(" in load_source


def test_shadow_ledger_does_not_feed_an_unapproved_active_epoch_to_011_bootstrap():
    repo = FakeRepository(epoch=repository.ActiveEpoch(
        id="unapproved-active", cutoff_at=repository.APPROVED_RECONSTRUCTION_CUTOFF,
        state="ACTIVE", baseline_wallet=Decimal("100"),
    ))
    repo.approved_active_epoch = lambda *_args, **_kwargs: None
    repo.ensure_approved_epoch = lambda _pool_id: pytest.fail(
        "011 reconstruction bootstrap must not inspect ACTIVE ledger epochs"
    )
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        ledger_mode="shadow", pool_kind="FUTURES",
        fetch_account=lambda: _account(
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 9_600),
        fetch_income=lambda **_: pytest.fail("unapproved epoch must not ingest"),
        clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "stale"
    assert ("state", "INELIGIBLE", "active epoch lacks approved ledger evidence") in repo.calls


def test_spot_ledger_coordinator_uses_fake_fetchers_and_replays_idempotently():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("90"), usdt_locked=Decimal("0"),
        inventory=(SpotAssetBalance("BTC", Decimal("1"), Decimal("0")),),
        source_event_time_ms=cutoff_ms + 9_000,
        fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="spot-snapshot",
    )
    trade = type("Trade", (), {
        "source": "binance_api_v3_my_trades", "venue_identity": "spot-trade-1",
        "venue_transaction_id": "1", "trade_id": "1", "symbol": "BTCUSDT",
        "base_asset": "BTC", "quote_asset": "USDT", "is_buyer": True,
        "quantity": Decimal("1"), "quote_quantity": Decimal("10"),
        "price": Decimal("10"), "commission": Decimal("0"),
        "commission_asset": "BTC", "event_time_ms": cutoff_ms + 1_000,
        "fetched_at_ms": cutoff_ms + 2_000, "raw_payload_hash": "spot-trade-hash",
    })()

    class SpotRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.spot_sources = {}
            self.source_rows = {}
        def ensure_pool(self, **kwargs):
            self.calls.append(("spot-pool", kwargs["observation"].asset))
            return "pool-id"
        def persist_spot_batch(self, **kwargs):
            for source in kwargs["trades"] + kwargs["cashflows"]:
                self.spot_sources.setdefault(source.venue_identity, source)
                self.source_rows.setdefault(source.venue_identity, len(self.source_rows) + 100)
            return dict(self.source_rows)
        def load_spot_sources(self, epoch_id):
            return tuple(self.spot_sources.values())

    repo = SpotRepo()
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot-pool",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT"),),
        fetch_account=lambda: observation,
        fetch_trades=lambda **_: [trade],
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    assert coordinator.run_once() == "leader"
    assert list(repo.source_rows) == ["spot-trade-1"]
    assert len(repo.journal) == 2
    base_appends = [call for call in repo.calls if call[0] == "append"
                    and call[3].endswith(":base")]
    quote_appends = [call for call in repo.calls if call[0] == "append"
                     and call[3].endswith(":quote")]
    assert all(call[2] == 100 for call in base_appends)
    assert all(call[2] is None for call in quote_appends)
    assert repo.reconciliations[-1]["status"] == "HEALTHY"
    assert ("state", "ELIGIBLE", None) in repo.calls


def test_spot_pending_cashflow_is_not_persisted_then_confirmed_replay_posts_once():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    observations = iter([
        SpotAccountObservation(
            account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
            usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
            source_event_time_ms=cutoff_ms + 8_000,
            fetched_at_ms=cutoff_ms + 8_500, raw_payload_hash="pending-snapshot",
        ),
        SpotAccountObservation(
            account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
            usdt_free=Decimal("105"), usdt_locked=Decimal("0"), inventory=(),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="confirmed-snapshot",
        ),
    ])
    pending = BinanceCashflowEvent(
        source="binance_sapi_v1_deposit_history", account_namespace="acct",
        event_type="DEPOSIT", asset="USDT", amount=Decimal("5"),
        venue_transaction_id="deposit-1", venue_identity="deposit-1",
        event_time_ms=cutoff_ms + 1_000, fetched_at_ms=cutoff_ms + 2_000,
        raw_payload_hash="pending-hash", status="0", is_settled=False,
        is_pending=True,
    )
    confirmed = replace(
        pending, raw_payload_hash="confirmed-hash", status="1", is_settled=True,
        is_pending=False,
    )
    deposits = iter([[pending], [confirmed]])

    class SpotCashRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.spot_sources = {}
            self.persisted_batches = []
        def ensure_pool(self, **_kwargs):
            return "pool-id"
        def persist_spot_batch(self, **kwargs):
            self.persisted_batches.append(tuple(kwargs["cashflows"]))
            for source in kwargs["cashflows"]:
                self.spot_sources[source.venue_identity] = source
            return {identity: index + 200 for index, identity in enumerate(self.spot_sources)}
        def load_spot_sources(self, _epoch_id):
            return tuple(self.spot_sources.values())

    repo = SpotCashRepo()
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT"),),
        fetch_account=lambda: next(observations), fetch_trades=lambda **_: [],
        fetch_deposits=lambda **_: next(deposits), fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    assert repo.persisted_batches == [()]
    assert repo.journal == {}
    assert coordinator.run_once() == "leader"
    assert repo.persisted_batches[-1] == (confirmed,)
    assert list(repo.journal) == ["venue:deposit-1"]


def test_spot_pending_cashflow_holds_cursor_until_confirmed_after_overlap_window():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    now = [cutoff_ms + 10_000]
    deposit_starts = []
    pending = BinanceCashflowEvent(
        source="binance_sapi_v1_deposit_history", account_namespace="acct",
        event_type="DEPOSIT", asset="USDT", amount=Decimal("5"),
        venue_transaction_id="delayed", venue_identity="delayed",
        event_time_ms=cutoff_ms + 1_000, fetched_at_ms=cutoff_ms + 2_000,
        raw_payload_hash="pending", status="0", is_settled=False,
        is_pending=True,
    )
    confirmed = replace(
        pending, raw_payload_hash="confirmed", status="1", is_settled=True,
        is_pending=False,
    )

    class DelayedRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.watermarks = {}
        def spot_watermarks(self, _pool_id, _epoch_id):
            return dict(self.watermarks)
        def advance_spot_watermarks(self, **kwargs):
            for endpoint, (_start, end) in kwargs["coverage"].items():
                self.watermarks[endpoint] = datetime.fromtimestamp(
                    end / 1000, tz=timezone.utc,
                )

    repo = DelayedRepo()
    def observation():
        return SpotAccountObservation(
            account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
            usdt_free=(
                Decimal("100")
                + (Decimal("5") if now[0] > cutoff_ms + 10_000 else 0)
            ),
            usdt_locked=Decimal("0"), inventory=(),
            source_event_time_ms=now[0] - 1_000,
            fetched_at_ms=now[0] - 500,
            raw_payload_hash=f"snapshot-{now[0]}",
        )
    deposits = iter([[pending], [confirmed]])
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT", "TRADING"),),
        fetch_account=observation, fetch_trades=lambda **_: [],
        fetch_deposits=lambda **kwargs: (
            deposit_starts.append(kwargs["start_time_ms"]) or next(deposits)
        ),
        fetch_withdrawals=lambda **_: [], fetch_transfers=lambda **_: [],
        clock_ms=lambda: now[0],
    )
    assert coordinator.run_once() == "leader"
    now[0] = cutoff_ms + 400_000
    assert coordinator.run_once() == "leader"
    assert deposit_starts[1] <= pending.event_time_ms
    assert list(repo.spot_sources) == ["delayed"]


def test_spot_terminal_failed_cashflow_is_not_persisted_and_does_not_pin_cursor():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    end_ms = cutoff_ms + 10_000
    failed = BinanceCashflowEvent(
        source="binance_sapi_v1_deposit_history", account_namespace="acct",
        event_type="DEPOSIT", asset="USDT", amount=Decimal("5"),
        venue_transaction_id="failed", venue_identity="failed",
        event_time_ms=cutoff_ms + 1_000, fetched_at_ms=cutoff_ms + 2_000,
        raw_payload_hash="failed", status="FAILED", is_settled=False,
        is_pending=False,
    )

    class FailedRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.coverage = None
        def persist_spot_batch(self, **kwargs):
            self.coverage = kwargs["coverage"]
            return super().persist_spot_batch(**kwargs)

    repo = FailedRepo()
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
        source_event_time_ms=end_ms - 1_000, fetched_at_ms=end_ms - 500,
        raw_payload_hash="failed-snapshot",
    )
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT"),),
        fetch_account=lambda: observation, fetch_trades=lambda **_: [],
        fetch_deposits=lambda **_: [failed], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: end_ms,
    )
    assert coordinator.run_once() == "leader"
    assert repo.spot_sources == {}
    assert repo.coverage["binance_spot:deposits"][1] == end_ms


def test_spot_non_usdt_trade_raw_source_persists_but_unvalued_economics_block():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    trade = type("Trade", (), {
        "source": "binance_api_v3_my_trades", "venue_identity": "eth-btc",
        "trade_id": "4", "symbol": "ETHBTC", "base_asset": "ETH",
        "quote_asset": "BTC", "is_buyer": True, "quantity": Decimal("1"),
        "quote_quantity": Decimal("0.01"), "price": Decimal("0.01"),
        "commission": Decimal("0"), "commission_asset": "ETH",
        "quote_usdt_value": None, "quote_valuation_time_ms": None,
        "quote_valuation_hash": None, "event_time_ms": cutoff_ms + 1_000,
        "fetched_at_ms": cutoff_ms + 2_000, "raw_payload_hash": "eth-btc-raw",
    })()
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
        source_event_time_ms=cutoff_ms + 9_000,
        fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="non-usdt-snapshot",
    )
    repo = LedgerFakeRepository()
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("ETHBTC", "ETH", "BTC"),),
        fetch_symbol_universe=lambda: (("ETHBTC", "ETH", "BTC"),),
        fetch_account=lambda: observation, fetch_trades=lambda **_: [trade],
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    assert tuple(repo.spot_sources) == ("eth-btc",)
    assert repo.journal == {}
    assert repo.reconciliations[-1]["status"] == "BROKEN"
    assert ("state", "INELIGIBLE", "Spot valuation evidence incomplete") in repo.calls


def test_spot_unresolved_trade_retry_recovers_from_separate_valuation_evidence():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    trade_fields = {
        "source": "binance_api_v3_my_trades", "venue_identity": "eth-btc-retry",
        "trade_id": "5", "symbol": "ETHBTC", "base_asset": "ETH",
        "quote_asset": "BTC", "is_buyer": True, "quantity": Decimal("1"),
        "quote_quantity": Decimal("0.01"), "price": Decimal("0.01"),
        "commission": Decimal("0"), "commission_asset": "ETH",
        "event_time_ms": cutoff_ms + 1_000,
        "fetched_at_ms": cutoff_ms + 2_000, "raw_payload_hash": "signed-raw-hash",
    }
    unresolved = type("Trade", (), {
        **trade_fields, "quote_usdt_value": None,
        "quote_valuation_time_ms": None, "quote_valuation_hash": None,
        "quote_valuation_payload": None,
    })()
    valued = type("Trade", (), {
        **trade_fields, "quote_usdt_value": Decimal("600"),
        "quote_valuation_time_ms": cutoff_ms + 1_000,
        "quote_valuation_hash": "public-valuation-hash",
        "quote_valuation_payload": ({"p": "60000", "q": "1"},),
    })()
    observations = iter((
        SpotAccountObservation(
            account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
            usdt_free=Decimal("100"), usdt_locked=Decimal("0"),
            inventory=(SpotAssetBalance("BTC", Decimal("0.01"), Decimal("0")),),
            source_event_time_ms=cutoff_ms + 8_000,
            fetched_at_ms=cutoff_ms + 8_500, raw_payload_hash="before-valuation",
        ),
        SpotAccountObservation(
            account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
            usdt_free=Decimal("100"), usdt_locked=Decimal("0"),
            inventory=(SpotAssetBalance("ETH", Decimal("1"), Decimal("0")),),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="after-valuation",
        ),
    ))
    fetched = iter(([unresolved], [valued]))

    class RecoveryRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.epoch = replace(
                self.epoch,
                spot_opening_assets=(("BTC", Decimal("0.01")),),
                spot_opening_costs=(("BTC", Decimal("590")),),
                spot_symbol_registry=(("ETHBTC", "ETH", "BTC"),),
            )
            self.raw_trade = None
            self.valuation = None
        def persist_spot_batch(self, **kwargs):
            for trade in kwargs["trades"]:
                if self.raw_trade is None:
                    self.raw_trade = trade
                assert self.raw_trade.raw_payload_hash == trade.raw_payload_hash
                if trade.quote_usdt_value is not None:
                    self.valuation = trade
            return {"eth-btc-retry": 501}
        def load_spot_sources(self, _epoch_id):
            if self.raw_trade is None:
                return ()
            if self.valuation is None:
                return (self.raw_trade,)
            return (self.valuation,)

    repo = RecoveryRepo()
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("ETHBTC", "ETH", "BTC"),),
        fetch_symbol_universe=lambda: (("ETHBTC", "ETH", "BTC"),),
        fetch_account=lambda: next(observations),
        fetch_trades=lambda **_: next(fetched),
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    assert repo.reconciliations[-1]["status"] == "BROKEN"
    assert coordinator.run_once() == "leader"
    assert repo.raw_trade is unresolved
    assert repo.valuation is valued
    assert repo.reconciliations[-1]["status"] == "HEALTHY"
    assert len(repo.journal) == 4
    assert repo.journal[
        "venue:eth-btc-retry:quote_disposal"
    ].amount == Decimal("10")


def test_spot_crash_after_durable_valuation_rebuilds_journal_from_repository():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    fields = {
        "source": "binance_api_v3_my_trades", "venue_identity": "crash-trade",
        "trade_id": "6", "symbol": "ETHBTC", "base_asset": "ETH",
        "quote_asset": "BTC", "is_buyer": True, "quantity": Decimal("1"),
        "quote_quantity": Decimal("0.01"), "price": Decimal("0.01"),
        "commission": Decimal("0"), "commission_asset": "ETH",
        "event_time_ms": cutoff_ms + 1_000,
        "fetched_at_ms": cutoff_ms + 2_000, "raw_payload_hash": "raw-hash",
    }
    unresolved = type("Trade", (), {
        **fields, "quote_usdt_value": None, "quote_valuation_time_ms": None,
        "quote_valuation_hash": None, "quote_valuation_payload": None,
    })()
    valued = type("Trade", (), {
        **fields, "quote_usdt_value": Decimal("600"),
        "quote_valuation_time_ms": cutoff_ms + 1_000,
        "quote_valuation_hash": "valuation-hash",
        "quote_valuation_payload": ({"p": "60000", "q": "1"},),
    })()
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("100"), usdt_locked=Decimal("0"),
        inventory=(SpotAssetBalance("ETH", Decimal("1"), Decimal("0")),),
        source_event_time_ms=cutoff_ms + 9_000,
        fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="crash-snapshot",
    )
    fetched = iter(([valued], [unresolved]))

    class CrashRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.epoch = replace(
                self.epoch,
                spot_opening_assets=(("BTC", Decimal("0.01")),),
                spot_opening_costs=(("BTC", Decimal("590")),),
                spot_symbol_registry=(("ETHBTC", "ETH", "BTC"),),
            )
            self.raw_trade = None
            self.valuation = None
            self.crash_before_first_append = True
            self.watermark_advances = 0
        def persist_spot_batch(self, **kwargs):
            for trade in kwargs["trades"]:
                if self.raw_trade is None:
                    self.raw_trade = unresolved
                assert trade.raw_payload_hash == self.raw_trade.raw_payload_hash
                if trade.quote_usdt_value is not None:
                    self.valuation = trade
            return {"crash-trade": 601}
        def load_spot_sources(self, _epoch_id):
            return (self.valuation or self.raw_trade,)
        def append_journal_event(self, **kwargs):
            if self.crash_before_first_append:
                self.crash_before_first_append = False
                raise RuntimeError("simulated crash before journal append")
            return super().append_journal_event(**kwargs)
        def advance_spot_watermarks(self, **_kwargs):
            self.watermark_advances += 1

    repo = CrashRepo()
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("ETHBTC", "ETH", "BTC"),),
        fetch_symbol_universe=lambda: (("ETHBTC", "ETH", "BTC"),),
        fetch_account=lambda: observation, fetch_trades=lambda **_: next(fetched),
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    with pytest.raises(RuntimeError, match="simulated crash"):
        coordinator.run_once()
    assert repo.valuation is valued
    assert repo.journal == {}
    assert repo.reconciliations == []
    assert repo.watermark_advances == 0

    assert coordinator.run_once() == "leader"
    assert len(repo.journal) == 4
    assert repo.journal[
        "venue:crash-trade:quote_disposal"
    ].amount == Decimal("10")
    assert repo.reconciliations[-1]["status"] == "HEALTHY"
    assert repo.watermark_advances == 1


def test_spot_later_cycle_replays_durable_source_links_outside_current_batch():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    trade = type("Trade", (), {
        "source_event_id": 701,
        "source": "binance_api_v3_my_trades", "venue_identity": "old-trade",
        "trade_id": "7", "symbol": "BTCUSDT", "base_asset": "BTC",
        "quote_asset": "USDT", "is_buyer": True, "quantity": Decimal("1"),
        "quote_quantity": Decimal("10"), "price": Decimal("10"),
        "commission": Decimal("0"), "commission_asset": "BTC",
        "event_time_ms": cutoff_ms + 1_000,
        "fetched_at_ms": cutoff_ms + 2_000, "raw_payload_hash": "old-trade-hash",
    })()
    cashflow = type("Cashflow", (), {
        "source_event_id": 702, "source": "binance_sapi_v1_deposit_history",
        "venue_identity": "old-deposit", "venue_transaction_id": "deposit-7",
        "event_type": "DEPOSIT", "asset": "USDT", "amount": Decimal("5"),
        "event_time_ms": cutoff_ms + 1_500,
        "fetched_at_ms": cutoff_ms + 2_500,
        "raw_payload_hash": "old-deposit-hash", "status": "1",
        "is_settled": True, "is_pending": False, "transfer_type": None,
        "principal_amount": Decimal("5"), "transaction_fee": Decimal("0"),
    })()
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("95"), usdt_locked=Decimal("0"),
        inventory=(SpotAssetBalance("BTC", Decimal("1"), Decimal("0")),),
        source_event_time_ms=cutoff_ms + 9_000,
        fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="later-snapshot",
    )

    class LaterRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            trade_events = main.spot_trade_journal_events(trade)
            cash_event = main.cashflow_journal_event(cashflow, pool_kind="SPOT")
            self.journal = {
                event.idempotency_key: event
                for event in (*trade_events, cash_event)
            }
            self.source_links = {
                event.idempotency_key: (
                    701 if event.idempotency_key.endswith(":base") else None
                )
                for event in trade_events
            }
            self.source_links[cash_event.idempotency_key] = 702
        def persist_spot_batch(self, **kwargs):
            assert kwargs["trades"] == []
            assert kwargs["cashflows"] == []
            return {}
        def load_spot_sources(self, _epoch_id):
            return (trade, cashflow)
        def append_journal_event(self, *, epoch_id, source_event_id, event):
            assert self.source_links[event.idempotency_key] == source_event_id
            return super().append_journal_event(
                epoch_id=epoch_id, source_event_id=source_event_id, event=event,
            )

    repo = LaterRepo()
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT"),),
        fetch_account=lambda: observation, fetch_trades=lambda **_: [],
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    assert len(repo.journal) == 3
    assert repo.reconciliations[-1]["status"] == "HEALTHY"


def test_spot_fully_compensated_trade_is_neutral_in_projection_and_not_reappended():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    trade = type("Trade", (), {
        "source_event_id": 801, "source": "binance_api_v3_my_trades",
        "venue_identity": "compensated-buy", "trade_id": "8",
        "symbol": "BTCUSDT", "base_asset": "BTC", "quote_asset": "USDT",
        "is_buyer": True, "quantity": Decimal("1"),
        "quote_quantity": Decimal("10"), "price": Decimal("10"),
        "commission": Decimal("0"), "commission_asset": "BTC",
        "event_time_ms": cutoff_ms + 1_000,
        "fetched_at_ms": cutoff_ms + 2_000, "raw_payload_hash": "buy-hash",
    })()
    originals = main.spot_trade_journal_events(trade)
    compensate = sys.modules["ledger"].compensate_event
    corrections = tuple(
        compensate(
            event, identity=f"neutralize-{index}",
            event_time_ms=cutoff_ms + 3_000 + index,
        )
        for index, event in enumerate(originals)
    )
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
        source_event_time_ms=cutoff_ms + 9_000,
        fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="neutral-snapshot",
    )

    class CompensatedRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.journal = {
                event.idempotency_key: event
                for event in (*originals, *corrections)
            }
        def persist_spot_batch(self, **_kwargs): return {}
        def load_spot_sources(self, _epoch_id): return (trade,)
        def append_journal_event(self, **_kwargs):
            raise AssertionError("fully compensated source must not be reappended")

    repo = CompensatedRepo()
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT"),),
        fetch_account=lambda: observation, fetch_trades=lambda **_: [],
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    assert len(repo.journal) == 4
    assert repo.reconciliations[-1]["expected_amount"] == Decimal("100")
    assert repo.reconciliations[-1]["status"] == "HEALTHY"


def test_spot_partial_source_compensation_fails_closed_without_heuristic_omission():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    trade = type("Trade", (), {
        "source_event_id": 802, "source": "binance_api_v3_my_trades",
        "venue_identity": "partial-buy", "trade_id": "9",
        "symbol": "BTCUSDT", "base_asset": "BTC", "quote_asset": "USDT",
        "is_buyer": True, "quantity": Decimal("1"),
        "quote_quantity": Decimal("10"), "price": Decimal("10"),
        "commission": Decimal("0"), "commission_asset": "BTC",
        "event_time_ms": cutoff_ms + 1_000,
        "fetched_at_ms": cutoff_ms + 2_000, "raw_payload_hash": "partial-hash",
    })()
    originals = main.spot_trade_journal_events(trade)
    correction = sys.modules["ledger"].compensate_event(
        originals[0], identity="partial-only", event_time_ms=cutoff_ms + 3_000,
    )
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
        source_event_time_ms=cutoff_ms + 9_000,
        fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="partial-snapshot",
    )

    class PartialRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.journal = {
                event.idempotency_key: event
                for event in (*originals, correction)
            }
        def persist_spot_batch(self, **_kwargs): return {}
        def load_spot_sources(self, _epoch_id): return (trade,)

    repo = PartialRepo()
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT"),),
        fetch_account=lambda: observation, fetch_trades=lambda **_: [],
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    with pytest.raises(RuntimeError, match="partial Spot source compensation"):
        coordinator.run_once()
    assert repo.reconciliations == []


def test_spot_production_projection_requires_and_uses_epoch_opening_evidence():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    trade = type("Trade", (), {
        "source": "binance_api_v3_my_trades", "venue_identity": "opening-sale",
        "trade_id": "2", "symbol": "BTCUSDT", "base_asset": "BTC",
        "quote_asset": "USDT", "is_buyer": False, "quantity": Decimal("0.5"),
        "quote_quantity": Decimal("6"), "price": Decimal("12"),
        "commission": Decimal("0"), "commission_asset": "USDT",
        "event_time_ms": cutoff_ms + 1_000, "fetched_at_ms": cutoff_ms + 2_000,
        "raw_payload_hash": "opening-sale-hash",
    })()
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("106"), usdt_locked=Decimal("0"),
        inventory=(SpotAssetBalance("BTC", Decimal("0.5"), Decimal("0")),),
        source_event_time_ms=cutoff_ms + 9_000,
        fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="opening-observation",
    )

    class OpeningRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.epoch = replace(
                self.epoch,
                spot_opening_assets=(("BTC", Decimal("1")),),
                spot_opening_costs=(("BTC", Decimal("10")),),
            )
            self.sources = {}
        def ensure_pool(self, **_kwargs):
            return "pool-id"
        def persist_spot_batch(self, **kwargs):
            for source in kwargs["trades"]:
                self.sources[source.venue_identity] = source
            return {identity: 301 for identity in self.sources}
        def load_spot_sources(self, _epoch_id):
            return tuple(self.sources.values())

    repo = OpeningRepo()
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT"),),
        fetch_account=lambda: observation, fetch_trades=lambda **_: [trade],
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    assert repo.reconciliations[-1]["status"] == "HEALTHY"


def test_configured_spot_symbols_are_swept_with_per_symbol_overlap_watermarks():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    calls = []

    class UniverseRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.watermarks = {}
            self.sources = {}
        def ensure_pool(self, **_kwargs): return "pool-id"
        def spot_watermarks(self, _pool_id, _epoch_id): return dict(self.watermarks)
        def spot_symbol_candidates(self, _pool_id, _epoch_id): return ()
        def persist_spot_batch(self, **kwargs):
            return {}
        def advance_spot_watermarks(self, **kwargs):
            for endpoint, (_start, end) in kwargs["coverage"].items():
                self.watermarks[endpoint] = datetime.fromtimestamp(end / 1000, tz=timezone.utc)
        def load_spot_sources(self, _epoch_id): return ()

    repo = UniverseRepo()
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
        source_event_time_ms=cutoff_ms + 599_000,
        fetched_at_ms=cutoff_ms + 599_500, raw_payload_hash="universe-snapshot",
    )
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (
            ("BTCUSDT", "BTC", "USDT"), ("ETHUSDT", "ETH", "USDT"),
        ), fetch_account=lambda: observation,
        fetch_trades=lambda **kwargs: calls.append(kwargs) or [],
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 600_000,
    )
    assert coordinator.run_once() == "leader"
    assert {call["symbol"] for call in calls} == {"BTCUSDT"}
    calls.clear()
    assert coordinator.run_once() == "leader"
    assert all(
        call["start_time_ms"] == cutoff_ms + 600_000 - main.DEFAULT_SPOT_OVERLAP_MS
        for call in calls
    )


def test_spot_reset_ignores_pre_epoch_watermarks_and_old_symbol_catalog():
    cutoff = datetime(2026, 11, 19, 18, 23, tzinfo=timezone.utc)
    cutoff_ms = int(cutoff.timestamp() * 1000)
    calls = []

    class ResetRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.epoch = replace(
                self.epoch,
                cutoff_at=cutoff,
                spot_symbol_registry=(("BTCUSDT", "BTC", "USDT"),),
            )

        def spot_watermarks(self, _pool_id, _epoch_id):
            return {
                "binance_spot:trades:OLDUSDT": cutoff - timedelta(hours=1),
            }

        def spot_watermarked_symbols(self, _pool_id, _epoch_id):
            return {"OLDUSDT"}

    repo = ResetRepo()
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("5000"), usdt_locked=Decimal("0"), inventory=(),
        source_event_time_ms=cutoff_ms + 9_000,
        fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="reset-snapshot",
    )
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT"),),
        fetch_account=lambda: observation,
        fetch_trades=lambda **kwargs: calls.append(kwargs) or [],
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )

    assert coordinator.run_once() == "leader"
    assert [call["symbol"] for call in calls] == ["BTCUSDT"]
    assert calls[0]["start_time_ms"] == cutoff_ms


def test_spot_symbol_sweep_is_bounded_round_robin_and_covers_non_usdt_quotes():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    batch_size = main.MAX_SPOT_SYMBOLS_PER_CYCLE
    universe = tuple(
        (f"ASSET{index}BTC", f"ASSET{index}", "BTC", "TRADING")
        for index in range(batch_size + 2)
    )
    calls = []

    class BatchRepo(LedgerFakeRepository):
        def __init__(self):
            super().__init__()
            self.watermarks = {}
        def spot_watermarks(self, _pool_id, _epoch_id): return dict(self.watermarks)
        def advance_spot_watermarks(self, **kwargs):
            for endpoint, (_start, end) in kwargs["coverage"].items():
                self.watermarks[endpoint] = datetime.fromtimestamp(
                    end / 1000, tz=timezone.utc,
                )

    repo = BatchRepo()
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
        source_event_time_ms=cutoff_ms + 9_000,
        fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="batch-universe",
    )
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="active", markets=(
            *(market[:3] for market in universe),
            ("CONFIGUSDT", "CONFIG", "USDT"),
        ),
        fetch_symbol_universe=lambda: universe, fetch_account=lambda: observation,
        fetch_trades=lambda **kwargs: calls.append(kwargs["symbol"]) or [],
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    first = set(calls)
    assert len(first) == batch_size
    assert repo.reconciliations[-1]["status"] == "BROKEN"
    assert repo.reconciliations[-1]["entry_authorization_enabled"] is False
    calls.clear()
    assert coordinator.run_once() == "leader"
    assert set(calls) - first
    assert repo.reconciliations[-1]["status"] == "HEALTHY"
    assert repo.reconciliations[-1]["entry_authorization_enabled"] is True
    assert len([
        call for call in repo.calls
        if call == ("capital_reservations", "pool-id", "ledger-epoch")
    ]) == 2
    first_reconciliation = next(
        index for index, call in enumerate(repo.calls)
        if call[0] == "spot_reconciliation"
    )
    first_expiry_sweep = next(
        index for index, call in enumerate(repo.calls)
        if call[0] == "expired_symbol_leases"
    )
    first_lease_release = next(
        index for index, call in enumerate(repo.calls)
        if call[0] == "symbol_leases"
    )
    first_reservation_reconciliation = next(
        index for index, call in enumerate(repo.calls)
        if call[0] == "capital_reservations"
    )
    assert (
        first_reconciliation < first_expiry_sweep
        < first_lease_release < first_reservation_reconciliation
    )
    assert all(
        symbol.endswith("BTC") or symbol in {"BTCUSDT", "CONFIGUSDT"}
        for symbol in first | set(calls)
    )


def test_spot_delisted_symbol_remains_in_sweep_from_immutable_epoch_registry():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    repo = LedgerFakeRepository()
    repo.epoch = replace(
        repo.epoch,
        spot_symbol_registry=(
            ("BTCUSDT", "BTC", "USDT"),
            ("OLDUSDT", "OLD", "USDT"),
        ),
    )
    calls = []
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
        source_event_time_ms=cutoff_ms + 9_000,
        fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="delisted-snapshot",
    )
    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot",
        ledger_mode="shadow", markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT", "TRADING"),),
        fetch_account=lambda: observation,
        fetch_trades=lambda **kwargs: calls.append(kwargs["symbol"]) or [],
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    assert set(calls) == {"BTCUSDT", "OLDUSDT"}


def test_spot_first_run_pages_old_cash_history_without_invented_retention_cutoff():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    clock_ms = main._subtract_calendar_months_ms(cutoff_ms, -4)
    calls = []
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
        source_event_time_ms=clock_ms - 1_000,
        fetched_at_ms=clock_ms - 500, raw_payload_hash="old-first-run",
    )
    coordinator = main.SpotObservationCoordinator(
        repository=LedgerFakeRepository(), account_namespace="acct",
        pool_key="spot", ledger_mode="shadow",
        markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT"),),
        fetch_account=lambda: observation,
        fetch_trades=lambda **kwargs: calls.append(kwargs["symbol"]) or [],
        fetch_deposits=lambda **_: calls.append("deposits") or [],
        fetch_withdrawals=lambda **_: calls.append("withdrawals") or [],
        fetch_transfers=lambda **_: calls.append("transfers") or [],
        clock_ms=lambda: clock_ms,
    )
    assert coordinator.run_once() == "leader"
    assert calls.count("deposits") == 2
    assert calls.count("withdrawals") == 2


def test_spot_calendar_three_month_first_run_chunks_cash_requests_below_ninety_days():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    clock_ms = main._subtract_calendar_months_ms(cutoff_ms, -3)
    cash_calls = []
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
        source_event_time_ms=clock_ms - 1_000,
        fetched_at_ms=clock_ms - 500, raw_payload_hash="three-month-first-run",
    )

    def fetch_cash(label, **kwargs):
        cash_calls.append((label, kwargs["start_time_ms"], kwargs["end_time_ms"]))
        return []

    coordinator = main.SpotObservationCoordinator(
        repository=LedgerFakeRepository(), account_namespace="acct",
        pool_key="spot", ledger_mode="shadow",
        markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT"),),
        fetch_account=lambda: observation, fetch_trades=lambda **_: [],
        fetch_deposits=lambda **kwargs: fetch_cash("deposit", **kwargs),
        fetch_withdrawals=lambda **kwargs: fetch_cash("withdrawal", **kwargs),
        fetch_transfers=lambda **_: [], clock_ms=lambda: clock_ms,
        stale_after_ms=30_000,
    )
    assert coordinator.run_once() == "leader"
    assert {label for label, _, _ in cash_calls} == {"deposit", "withdrawal"}
    assert len(cash_calls) == 4
    assert all(
        end_ms - start_ms < 90 * 86_400_000
        for _, start_ms, end_ms in cash_calls
    )


def test_spot_current_balance_uses_configured_market_union_for_coverage():
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    calls = []
    observation = SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
        usdt_free=Decimal("100"), usdt_locked=Decimal("0"),
        inventory=(SpotAssetBalance("MANUAL", Decimal("1"), Decimal("0")),),
        source_event_time_ms=cutoff_ms + 9_000,
        fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="manual-balance",
    )
    coordinator = main.SpotObservationCoordinator(
        repository=LedgerFakeRepository(), account_namespace="acct",
        pool_key="spot", ledger_mode="shadow",
        markets=(("MANUALUSDT", "MANUAL", "USDT"),),
        fetch_symbol_universe=lambda: (("BTCUSDT", "BTC", "USDT"),),
        fetch_account=lambda: observation,
        fetch_trades=lambda **kwargs: calls.append(kwargs["symbol"]) or [],
        fetch_deposits=lambda **_: [], fetch_withdrawals=lambda **_: [],
        fetch_transfers=lambda **_: [], clock_ms=lambda: cutoff_ms + 10_000,
    )
    assert coordinator.run_once() == "leader"
    assert "MANUALUSDT" in calls


def test_database_disconnect_discards_runtime_and_reacquires_before_signed_fetch():
    psycopg2 = pytest.importorskip("psycopg2")
    events = []
    health = []

    class RuntimeConnection:
        def __init__(self, label):
            self.label = label
            self.closed = False
            self.rollbacks = 0

        def rollback(self):
            self.rollbacks += 1

        def close(self):
            self.closed = True
            events.append(("close", self.label))

    class RuntimeRepository(FakeRepository):
        def __init__(self, connection, *, fail):
            super().__init__()
            self.connection = connection
            self.fail = fail

        def try_acquire_leader(self, pool_key):
            events.append(("lock", self.connection.label))
            return super().try_acquire_leader(pool_key)

        def ensure_pool(self, **kwargs):
            result = super().ensure_pool(**kwargs)
            if self.fail:
                raise psycopg2.OperationalError("database connection lost")
            return result

        def release_leader(self):
            events.append(("release", self.connection.label))

    connections = [RuntimeConnection("dead"), RuntimeConnection("fresh")]
    repositories = []

    def connect():
        connection = connections[len(repositories)]
        events.append(("connect", connection.label))
        return connection

    def make_repository(connection, *, revision):
        repo = RuntimeRepository(connection, fail=connection.label == "dead")
        repositories.append(repo)
        return repo

    def make_coordinator(**kwargs):
        repo = kwargs["repository"]
        return main.ObservationCoordinator(
            **kwargs,
            fetch_account=lambda: events.append(
                ("signed", repo.connection.label)
            ) or _account(),
            fetch_account_identity=lambda: _identity(
                fetched_at_ms=1_700_000_009_600
            ),
            fetch_income=lambda **_: [],
            clock_ms=lambda: 1_700_000_010_000,
        )

    runtime = main.ReconnectingCoordinatorRuntime(
        connection_factory=connect,
        repository_factory=make_repository,
        coordinator_factory=make_coordinator,
        revision="runtime-test",
        account_namespace="acct",
        pool_key="pool",
        health_writer=health.append,
    )
    assert runtime.run_cycle() == "stale"
    assert connections[0].closed is True
    assert runtime.run_cycle() == "leader"
    assert health == ["stale", "leader"]
    assert len(repositories) == 2
    assert events.index(("lock", "dead")) < events.index(("signed", "dead"))
    assert events.index(("lock", "fresh")) < events.index(("signed", "fresh"))
    assert events.count(("signed", "dead")) == 1
    assert events.index(("close", "dead")) < events.index(("connect", "fresh"))


def test_income_overlap_never_crosses_epoch_cutoff():
    cutoff = repository.APPROVED_RECONSTRUCTION_CUTOFF
    cutoff_ms = int(cutoff.timestamp() * 1000)
    watermark = datetime.fromtimestamp((cutoff_ms + 10_000) / 1000, tz=timezone.utc)
    repo = FakeRepository(
        watermark=watermark,
        epoch=repository.ActiveEpoch(id="epoch-id", cutoff_at=cutoff),
    )
    income_args = []
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        fetch_account=lambda: _account(
            source_event_time_ms=cutoff_ms + 19_000,
            fetched_at_ms=cutoff_ms + 19_500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=cutoff_ms + 19_600),
        fetch_income=lambda **kwargs: income_args.append(kwargs) or [_income()],
        clock_ms=lambda: cutoff_ms + 20_000,
        income_overlap_ms=30_000,
    )
    assert coordinator.run_once() == "leader"
    assert income_args[0]["start_time_ms"] == cutoff_ms
    income_call = next(call for call in repo.calls if call[0] == "income")
    assert income_call[1]["overlap_boundary"] == cutoff


def test_absent_signed_observation_marks_existing_pool_stale_without_snapshot():
    repo = FakeRepository()
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        fetch_account=lambda: None, fetch_income=lambda **_: [],
        clock_ms=lambda: 1_700_000_010_000,
    )
    assert coordinator.run_once() == "stale"
    assert ("state", "STALE", "account observation unavailable") in repo.calls
    assert not any(call[0] == "snapshot" for call in repo.calls)


@pytest.mark.parametrize(
    "observation,expected_freshness,expected_pool_state,reason",
    [
        (
            _account(single_asset_eligible=False), "INVALID_MODE", "INELIGIBLE",
            "single-asset mode unproven",
        ),
        (
            _account(asset="BUSD"), "MISSING", "INELIGIBLE",
            "USDT asset row unproven",
        ),
        (
            _account(fetched_at_ms=1_699_999_900_000), "STALE", "STALE",
            "account observation stale",
        ),
    ],
)
def test_rejected_signed_observation_is_persisted_before_pool_state(
    observation, expected_freshness, expected_pool_state, reason
):
    repo = FakeRepository()
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        fetch_account=lambda: observation, fetch_income=lambda **_: [],
        fetch_account_identity=lambda: _identity(fetched_at_ms=1_700_000_009_500),
        clock_ms=lambda: 1_700_000_010_000,
    )
    assert coordinator.run_once() == "stale"
    snapshot = next(call for call in repo.calls if call[0] == "snapshot")
    state = ("state", expected_pool_state, reason)
    assert snapshot[1:] == ("same-epoch", observation.raw_payload_hash, expected_freshness)
    assert state in repo.calls
    assert repo.calls.index(snapshot) < repo.calls.index(state)
    component = next(call for call in repo.calls if call[0] == "component")
    assert component[1]["state"] == "DEGRADED"


def test_missing_epoch_bootstraps_reconstruction_and_stays_blocked_after_coverage():
    repo = FakeRepository(epoch=None)
    income_args = []
    cycle_end_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000) + 10_000
    observation = _account(
        source_event_time_ms=cycle_end_ms - 1_000,
        fetched_at_ms=cycle_end_ms - 500,
    )
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        fetch_account=lambda: observation,
        fetch_account_identity=lambda: _identity(fetched_at_ms=cycle_end_ms - 400),
        fetch_income=lambda **kwargs: income_args.append(kwargs) or [],
        clock_ms=lambda: cycle_end_ms,
    )
    assert coordinator.run_once() == "leader"
    assert ("ensure_epoch", "pool-id") in repo.calls
    assert income_args == [{
        "account_namespace": "acct",
        "start_time_ms": int(
            repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000
        ),
        "end_time_ms": cycle_end_ms,
    }]
    income_call = next(call for call in repo.calls if call[0] == "income")
    assert income_call[1]["covered_through"] == datetime.fromtimestamp(
        cycle_end_ms / 1000, tz=timezone.utc
    )
    assert not any(call[0] == "activate" for call in repo.calls)
    assert (
        "state", "RECONSTRUCTING", "approved reconstruction incomplete"
    ) in repo.calls
    component_call = next(call for call in repo.calls if call[0] == "component")
    assert component_call[1]["state"] == "RUNNING"
    assert component_call[1]["income_watermark_ms"] == cycle_end_ms


def test_reconstruction_persistence_failure_never_promotes_pool():
    class FailingRepository(FakeRepository):
        def persist_income_batch(self, **kwargs):
            super().persist_income_batch(**kwargs)
            raise RuntimeError("persistence failed")

    repo = FailingRepository(epoch=None)
    cycle_end_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000) + 10_000
    observation = _account(
        source_event_time_ms=cycle_end_ms - 1_000,
        fetched_at_ms=cycle_end_ms - 500,
    )
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        fetch_account=lambda: observation, fetch_income=lambda **_: [],
        fetch_account_identity=lambda: _identity(fetched_at_ms=cycle_end_ms - 400),
        clock_ms=lambda: cycle_end_ms,
    )
    with pytest.raises(RuntimeError, match="persistence failed"):
        coordinator.run_once()
    assert not any(
        call[0] == "state" and call[1] != "RECONSTRUCTING"
        for call in repo.calls
    )


def test_empty_reconstruction_window_advances_next_cycle_start_from_coverage():
    repo = FakeRepository(epoch=None)
    starts = []
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    cycle_times = iter((
        cutoff_ms + 600_000,
        cutoff_ms + 600_000,
        cutoff_ms + 660_000,
        cutoff_ms + 660_000,
    ))
    current = [cutoff_ms + 600_000]

    def clock_ms():
        current[0] = next(cycle_times)
        return current[0]

    observation = _account(
        source_event_time_ms=cutoff_ms + 599_000,
        fetched_at_ms=cutoff_ms + 599_500,
    )
    coordinator = main.ObservationCoordinator(
        repository=repo,
        account_namespace="acct",
        pool_key="pool",
        fetch_account=lambda: replace(
            observation,
            source_event_time_ms=current[0] - 1_000,
            fetched_at_ms=current[0] - 500,
        ),
        fetch_account_identity=lambda: _identity(fetched_at_ms=current[0] - 400),
        fetch_income=lambda **kwargs: starts.append(kwargs["start_time_ms"]) or [],
        clock_ms=clock_ms,
        income_overlap_ms=300_000,
        stale_after_ms=1_000_000,
    )
    assert coordinator.run_once() == "leader"
    assert coordinator.run_once() == "leader"
    assert starts == [cutoff_ms, cutoff_ms + 300_000]


def test_poll_sleep_targets_five_second_start_to_start_cadence():
    sleeps = []
    main._sleep_to_poll_deadline(
        10.0, monotonic=lambda: 11.25, sleep=sleeps.append
    )
    main._sleep_to_poll_deadline(
        10.0, monotonic=lambda: 16.0, sleep=sleeps.append
    )
    assert sleeps == [3.75, 0.0]


def test_poll_sleep_honors_rate_limit_retry_after():
    sleeps = []
    main._sleep_to_poll_deadline(
        10.0, monotonic=lambda: 11.25, sleep=sleeps.append,
        minimum_delay_seconds=17,
    )
    assert sleeps == [17]


def test_runtime_carries_rate_limit_delay_to_outer_cadence():
    health = []
    runtime = main.ReconnectingCoordinatorRuntime(
        connection_factory=lambda: pytest.fail("already connected"),
        revision="test", account_namespace="acct", pool_key="pool",
        health_writer=health.append,
    )

    class LimitedCoordinator:
        def run_once(self):
            raise main.BinanceRateLimitError(23)

    runtime.coordinator = LimitedCoordinator()
    assert runtime.run_cycle() == "stale"
    assert health == ["stale"]
    assert runtime.consume_retry_after_seconds() == 23
    assert runtime.consume_retry_after_seconds() == 0


def test_spot_symbol_batch_aborts_immediately_on_rate_limit():
    repo = LedgerFakeRepository()
    repo.epoch = replace(
        repo.epoch,
        spot_symbol_registry=(
            ("BTCUSDT", "BTC", "USDT"),
            ("ETHUSDT", "ETH", "USDT"),
        ),
    )
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    calls = []

    def rate_limited(**kwargs):
        calls.append(kwargs["symbol"])
        raise main.BinanceRateLimitError(23)

    coordinator = main.SpotObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="spot-pool",
        ledger_mode="shadow",
        markets=(("BTCUSDT", "BTC", "USDT"),),
        fetch_symbol_universe=lambda: (
            ("BTCUSDT", "BTC", "USDT", "TRADING"),
            ("ETHUSDT", "ETH", "USDT", "TRADING"),
        ),
        fetch_account=lambda: SpotAccountObservation(
            account_uid=123456789,
        source="binance_api_v3_account", asset="USDT",
            usdt_free=Decimal("100"), usdt_locked=Decimal("0"), inventory=(),
            source_event_time_ms=cutoff_ms + 9_000,
            fetched_at_ms=cutoff_ms + 9_500, raw_payload_hash="spot-snapshot",
        ),
        fetch_trades=rate_limited, fetch_deposits=lambda **_: [],
        fetch_withdrawals=lambda **_: [], fetch_transfers=lambda **_: [],
        clock_ms=lambda: cutoff_ms + 10_000,
    )
    with pytest.raises(main.BinanceRateLimitError):
        coordinator.run_once()
    assert len(calls) == 1


def test_service_reuses_task2_sources_and_canonical_dsn_without_reset_surface():
    source = (COORDINATOR / "main.py").read_text()
    assert "fetch_futures_account_observation" in source
    assert "fetch_futures_income_events" in source
    assert 'resolve_dsn("accounting")' in source
    for forbidden in ("hmac", "urlopen", "/fapi/", "reset_epoch", "requests.get"):
        assert forbidden not in source


def test_compose_wires_mode_secret_health_and_failure_is_not_a_dependency():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    service = compose["services"]["accounting-coordinator"]
    assert service["environment"]["ACCOUNTING_MODE"] == "${ACCOUNTING_MODE:-off}"
    assert service["environment"]["ACCOUNTING_LEDGER_MODE"] == "${ACCOUNTING_LEDGER_MODE:-shadow}"
    assert service["environment"]["ACCOUNTING_POOL_KIND"] == "${ACCOUNTING_POOL_KIND:-futures}"
    assert service["environment"]["ACCOUNTING_DSN_FILE"] == "/run/secrets/accounting_dsn"
    assert service["healthcheck"]
    assert "accounting-coordinator" not in compose["services"]["manager"].get("depends_on", {})
    assert compose["services"]["manager"]["environment"]["ACCOUNTING_MODE"] == "${ACCOUNTING_MODE:-off}"
    assert compose["services"]["manager"]["environment"]["ACCOUNTING_MANAGER_DSN_FILE"] == "/run/secrets/accounting_manager_dsn"
    assert {
        item.get("source") if isinstance(item, dict) else item
        for item in compose["services"]["manager"]["secrets"]
    } >= {"accounting_manager_dsn"}
    assert compose["services"]["telegram-relay"]["environment"]["ACCOUNTING_MODE"] == "${ACCOUNTING_MODE:-off}"
    monitored = compose["services"]["health-monitor"]["environment"]["HEALTH_MONITOR_CONTAINERS"]
    assert "nt-v3-accounting-coordinator" in monitored
    spot = compose["services"]["spot-accounting-coordinator"]
    assert spot["image"] == service["image"]
    assert spot["build"] == service["build"]
    assert spot["environment"]["ACCOUNTING_POOL_KIND"] == "spot"
    assert service["environment"]["ACCOUNTING_POOL_KEY"] == (
        "${ACCOUNTING_POOL_KEY:-binance_usdtm_futures}"
    )
    assert spot["environment"]["ACCOUNTING_POOL_KEY"] == (
        "${ACCOUNTING_SPOT_POOL_KEY:-binance_spot}"
    )
    assert spot["container_name"] == "nt-v3-spot-accounting-coordinator"
    assert spot["healthcheck"]
    assert "nt-v3-spot-accounting-coordinator" in monitored

    expected_binance_runtime = {
        "ACCOUNTING_BINANCE_MODE": "${ACCOUNTING_BINANCE_MODE:-demo}",
        "STRATEGY_MODE": "${ACCOUNTING_BINANCE_MODE:-demo}",
        "BINANCE_FAPI_BASE_URL": (
            "${ACCOUNTING_BINANCE_FAPI_BASE_URL:-https://demo-fapi.binance.com}"
        ),
        "BINANCE_SPOT_BASE_URL": (
            "${ACCOUNTING_BINANCE_SPOT_BASE_URL:-https://demo-api.binance.com}"
        ),
    }
    for service_name in (
        "manager", "accounting-coordinator", "spot-accounting-coordinator",
    ):
        environment = compose["services"][service_name]["environment"]
        assert {
            key: environment.get(key) for key in expected_binance_runtime
        } == expected_binance_runtime
    assert compose["services"]["manager"]["environment"][
        "ACCOUNTING_SPOT_MARKETS"
    ] == "${ACCOUNTING_SPOT_MARKETS:-}"
    assert compose["services"]["manager"]["environment"][
        "ACCOUNTING_DEMO_RESET_ALLOW_UNCOVERED_SPOT"
    ] == "${ACCOUNTING_DEMO_RESET_ALLOW_UNCOVERED_SPOT:-false}"
    assert compose["services"]["spot-accounting-coordinator"]["environment"][
        "ACCOUNTING_DEMO_ALLOW_UNAVAILABLE_CASHFLOWS"
    ] == "${ACCOUNTING_DEMO_ALLOW_UNAVAILABLE_CASHFLOWS:-false}"


def test_security_and_provisioning_scripts_cover_coordinator_narrowly():
    grants = (ROOT / "scripts/role-separation-grants.sql").read_text()
    assert "GRANT INSERT ON events TO accounting_component_state_writer" in grants
    assert "GRANT USAGE ON SEQUENCE events_id_seq TO accounting_component_state_writer" in grants
    assert "GRANT accounting_component_state_writer TO accounting_coordinator" in grants
    assert "accounting_component_state_reader" not in grants
    assert "GRANT DELETE" not in "\n".join(
        line for line in grants.splitlines() if "accounting_coordinator" in line
    )
    assert "accounting_dsn" in (ROOT / "scripts/init-secrets.sh").read_text()
    assert "accounting_manager_dsn" in (ROOT / "scripts/init-secrets.sh").read_text()
    assert "accounting_manager|accounting_manager_dsn|" in (
        ROOT / "scripts/provision-db-credentials.sh"
    ).read_text()
    assert "accounting_dsn" in (ROOT / "scripts/preflight.sh").read_text()


def test_existing_health_endpoints_surface_coordinator_without_new_route():
    admin = (ROOT / "nui/manager/routers/admin.py").read_text()
    manager = (ROOT / "nui/manager/manager.py").read_text()
    diagnostics = (ROOT / "nui/manager/routers/diagnostics.py").read_text()
    assert '"accounting": _probe_accounting(_mgr._pg_accounting_conn)' in admin
    assert '_pg_accounting_conn = _init_pg_conn_from_kind(' in manager
    assert 'kind="accounting_manager"' in manager
    assert "accounting-coordinator" in diagnostics
    assert "/accounting/health" not in admin + diagnostics


def test_compose_healthcheck_distinguishes_live_process_from_stale_accounting(
    monkeypatch, tmp_path
):
    health = tmp_path / "health"
    monkeypatch.setattr(main, "HEALTH_PATH", health)
    monkeypatch.setattr(main.time, "time", lambda: 1000)
    health.write_text("999 leader\n")
    assert main.healthcheck() == 0
    health.write_text("999 follower\n")
    assert main.healthcheck() == 0
    health.write_text("999 stale\n")
    assert main.healthcheck() == 1
    health.write_text("900 leader\n")
    assert main.healthcheck() == 1


def test_admin_accounting_probe_reports_off_unknown_and_stale(monkeypatch):
    from nui.manager.routers import admin
    from nui.sdk.settings import reset_settings_cache_for_tests

    monkeypatch.setenv("ACCOUNTING_MODE", "off")
    reset_settings_cache_for_tests()
    assert admin._probe_accounting(None)["state"] == "OFF"

    monkeypatch.setenv("ACCOUNTING_MODE", "observe")
    reset_settings_cache_for_tests()
    assert admin._probe_accounting(None)["state"] == "UNKNOWN"

    class HealthCursor(Cursor):
        def execute(self, sql, params=()):
            self.row = {
                "pool_id": "pool",
                "epoch_id": "epoch",
                "eligibility_state": "RECONSTRUCTING",
                "epoch_state": "RECONSTRUCTING",
                "snapshot_fetched_at": datetime.fromtimestamp(990, tz=timezone.utc),
                "income_covered_through": datetime.fromtimestamp(995, tz=timezone.utc),
            }

    class HealthConnection(Connection):
        def cursor(self, **_):
            return HealthCursor(self)

    class Pool:
        def connection(self):
            return HealthConnection()

    monkeypatch.setattr(admin.time, "time", lambda: 1000)
    probe = admin._probe_accounting(Pool())
    assert probe["state"] == "RECONSTRUCTING" and probe["ok"] is True
    reset_settings_cache_for_tests()
