from __future__ import annotations

from decimal import Decimal
import importlib.util
from pathlib import Path
import sys

from nui.sdk.accounting_types import FuturesAccountObservation, SpotAccountObservation


ROOT = Path(__file__).resolve().parents[2]
COORDINATOR = ROOT / "ops/accounting-coordinator"
sys.path.insert(0, str(COORDINATOR))
spec = importlib.util.spec_from_file_location("phase2_restart_main", COORDINATOR / "main.py")
main = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(main)
repository = sys.modules["repository"]


def _observation(now_ms):
    return FuturesAccountObservation(
        source="binance_fapi_v2_account", asset="USDT",
        wallet_balance=Decimal("100"), total_margin_balance=Decimal("100"),
        total_unrealized_profit=Decimal("0"), available_balance=Decimal("100"),
        account_mode="single_asset", position_mode="hedge",
        single_asset_eligible=True, source_event_time_ms=now_ms - 100,
        fetched_at_ms=now_ms, raw_payload_hash="same-signed-account",
    )


def _identity(now_ms):
    return SpotAccountObservation(
        account_uid=123456789,
        source="binance_api_v3_account",
        asset="USDT",
        usdt_free=Decimal("0"),
        usdt_locked=Decimal("0"),
        inventory=(),
        source_event_time_ms=now_ms - 100,
        fetched_at_ms=now_ms,
        raw_payload_hash="same-signed-identity",
    )


class DurableEpochStore:
    def __init__(self):
        self.epoch = repository.ActiveEpoch(
            id="durable-epoch", cutoff_at=repository.APPROVED_RECONSTRUCTION_CUTOFF,
            state="RECONSTRUCTING", baseline_wallet=None,
        )
        self.watermark = repository.APPROVED_RECONSTRUCTION_CUTOFF
        self.calls = []

    def try_acquire_leader(self, pool_key):
        self.calls.append(("lock", pool_key))
        return True

    def release_leader(self):
        self.calls.append(("unlock",))

    def initialize_risk_timezone(self, risk_timezone):
        self.calls.append(("risk_timezone", risk_timezone))
        return {"risk_timezone": risk_timezone, "warning": None}

    def ensure_pool(self, **_kwargs):
        return "pool-id"

    def pool_id(self, _pool_key):
        return "pool-id"

    def materialize_futures_source_settlement_expiry(self, **_kwargs):
        return None

    def active_epoch(self, _pool_id):
        return self.epoch

    def approved_active_epoch(self, *_args, **_kwargs):
        return None

    def reconstructing_epoch(self, *_args, **_kwargs):
        return self.epoch

    def ensure_approved_epoch(self, _pool_id):
        raise AssertionError("restart must resume the durable epoch, not bootstrap another")

    def persist_account_snapshot(self, _pool, epoch_id, _observation, **_kwargs):
        self.calls.append(("snapshot", epoch_id))
        return 1

    def income_watermark(self, _pool_id, _epoch_id):
        return self.watermark

    def persist_income_batch(self, **kwargs):
        self.calls.append(("income", kwargs["epoch_id"], kwargs["overlap_boundary"]))
        self.watermark = kwargs["covered_through"]

    def load_income_sources(self, _epoch_id):
        return ()

    def load_journal_events(self, _epoch_id):
        return ()

    def mark_pool_state(self, _pool_id, state, reason=None):
        self.calls.append(("state", state, reason))

    def publish_component_state(self, **kwargs):
        self.calls.append(("component", kwargs["epoch_id"]))


def test_process_restart_reacquires_lock_resumes_same_epoch_and_replays_overlap():
    store = DurableEpochStore()
    cutoff_ms = int(repository.APPROVED_RECONSTRUCTION_CUTOFF.timestamp() * 1000)
    now_ms = cutoff_ms + 600_000
    income_windows = []

    def coordinator_factory(**kwargs):
        return main.ObservationCoordinator(
            **kwargs, ledger_mode="shadow", pool_kind="FUTURES",
            fetch_account=lambda: _observation(now_ms),
            fetch_account_identity=lambda: _identity(now_ms),
            fetch_income=lambda **query: income_windows.append(query) or [],
            clock_ms=lambda: now_ms, income_overlap_ms=30_000,
            stale_after_ms=60_000,
        )

    runtime = main.ReconnectingCoordinatorRuntime(
        connection_factory=lambda: type("Connection", (), {"close": lambda self: None})(),
        repository_factory=lambda _connection, revision: store,
        coordinator_factory=coordinator_factory,
        revision="phase2", account_namespace="acct", pool_key="pool",
        ledger_mode=None, health_writer=lambda _state: None,
    )
    assert runtime.run_cycle() == "leader"
    runtime.close()
    now_ms += 60_000
    assert runtime.run_cycle() == "leader"

    assert [call for call in store.calls if call[0] == "snapshot"] == [
        ("snapshot", "durable-epoch"), ("snapshot", "durable-epoch")
    ]
    assert [call for call in store.calls if call[0] == "lock"] == [
        ("lock", "pool"), ("lock", "pool")
    ]
    assert len(income_windows) == 2
    assert income_windows[1]["start_time_ms"] == income_windows[1]["end_time_ms"] - 90_000
