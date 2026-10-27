"""Phase-1 contracts for the read-only Binance observation coordinator."""
from __future__ import annotations

import importlib.util
import select
import sys
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from nui.sdk.accounting_types import FuturesAccountObservation, FuturesIncomeEvent
from tests.accounting.test_011_accounting_observation import accounting_pg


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


def test_live_postgres_single_writer_restart_transaction_and_notification(accounting_pg):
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
        pool_id = writer.ensure_pool(
            pool_key="live-pool", account_namespace="acct", observation=_account()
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
    watermark_calls = [c for c in conn.calls if "accounting_ingestion_watermarks" in c[0]]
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
        if "INSERT INTO public.accounting_ingestion_watermarks" in call[0]
    )
    assert params[2:4] == (covered_through, None)
    assert isinstance(params[5], datetime) and params[5].tzinfo is not None
    assert params[5] != covered_through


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
    assert not any("accounting_ingestion_watermarks" in sql for sql, _ in conn.calls)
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
    assert not any("accounting_ingestion_watermarks" in sql for sql, _ in conn.calls)
    assert conn.rollbacks == 1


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


def test_ensure_pool_is_provisional_until_observation_cycle_commits():
    conn = Connection(rows=[("pool-id",)])
    repo = repository.AccountingRepository(conn, revision="revision-7")
    assert repo.ensure_pool(
        pool_key="pool", account_namespace="acct", observation=_account()
    ) == "pool-id"
    sql, params = next(c for c in conn.calls if "INSERT INTO public.accounting_pools" in c[0])
    assert params[4:] == ("RECONSTRUCTING", "observation cycle pending")
    assert conn.commits == 1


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

    def ensure_pool(self, *, pool_key, account_namespace, observation):
        self.calls.append(("pool", observation.single_asset_eligible))
        return "pool-id"

    def active_epoch(self, pool_id):
        self.calls.append(("epoch", pool_id))
        return self.epoch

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

    def income_watermark(self, pool_id):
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


def test_passive_follower_makes_no_signed_reads():
    repo = FakeRepository(leader=False)
    signed_calls = []
    coordinator = main.ObservationCoordinator(
        repository=repo, account_namespace="acct", pool_key="pool",
        fetch_account=lambda: signed_calls.append("account"),
        fetch_income=lambda **_: signed_calls.append("income"),
        clock_ms=lambda: 1_700_000_001_000,
    )
    assert coordinator.run_once() == "follower"
    assert signed_calls == []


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
    assert service["environment"]["ACCOUNTING_DSN_FILE"] == "/run/secrets/accounting_dsn"
    assert service["healthcheck"]
    assert "accounting-coordinator" not in compose["services"]["manager"].get("depends_on", {})
    assert compose["services"]["manager"]["environment"]["ACCOUNTING_MODE"] == "${ACCOUNTING_MODE:-off}"
    assert compose["services"]["manager"]["environment"]["ACCOUNTING_DSN_FILE"] == "/run/secrets/accounting_dsn"
    assert {
        item.get("source") if isinstance(item, dict) else item
        for item in compose["services"]["manager"]["secrets"]
    } >= {"accounting_manager_dsn"}
    assert compose["services"]["telegram-relay"]["environment"]["ACCOUNTING_MODE"] == "${ACCOUNTING_MODE:-off}"
    monitored = compose["services"]["health-monitor"]["environment"]["HEALTH_MONITOR_CONTAINERS"]
    assert "nt-v3-accounting-coordinator" in monitored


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
    assert 'kind="accounting"' in manager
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
