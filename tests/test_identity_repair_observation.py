from __future__ import annotations

import pytest

from nui.sdk.identity_repair_observation import IdentityRepairObservationRequest
from nui.sdk.identity_repair_observation import record_identity_repair_observation


class _Cursor:
    def __init__(self, result=None, error: Exception | None = None):
        self.calls = []
        self.result = result
        self.error = error

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params):
        self.calls.append((sql, params))
        if self.error is not None:
            raise self.error

    def fetchone(self):
        return self.result


class _Conn:
    def __init__(self, result=None, error: Exception | None = None, *, autocommit=False):
        self.closed = 0
        self.autocommit = autocommit
        self.cursor_obj = _Cursor(result=result, error=error)
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def _request(**overrides) -> IdentityRepairObservationRequest:
    values = {
        "manager_strategy_id": "at_v11_ho_binance_nt",
        "nt_strategy_id": "AdaptiveTrendV11_NT-001",
        "venue": "BINANCE",
        "account_id": "BINANCE-001",
        "position_mode": "HEDGING",
        "readiness_client_id": "BINANCE",
        "cache_position_id": "BTCUSDT-PERP.BINANCE-LONG",
        "cache_opening_client_order_id": "O-20261017-120000-001-AT11-1",
        "reported_position_id": "BTCUSDT-PERP.BINANCE-LONG",
        "cache_instrument_id": "BTCUSDT-PERP.BINANCE",
        "cache_direction": "LONG",
        "cache_quantity": "0.0100",
        "reported_quantity": "0.01",
        "reported_position_side": "LONG",
        "cache_entry_price": "67123.5000",
        "reported_entry_price": "67123.50",
        "outcome": "COMPLETE",
        "health": "HEALTHY",
        "provenance": ("NATIVE",),
        "request_id": "9bddadc9-6eb4-4af1-bc9b-822f96847510",
        "request_generation": 12,
        "mode_source_generation": 12,
        "mode_source_timestamp_ns": 1_760_000_000_000_100_000,
        "requested_at_ns": 1_760_000_000_000_000_000,
        "reported_observed_at_ns": 1_760_000_000_000_200_000,
        "completed_at_ns": 1_760_000_000_000_300_000,
        "readiness_evidence_received_at_ns": 1_760_000_000_001_000_000,
        "deadline_ns": 1_760_000_005_000_000_000,
        "freshness_ns": 5_000_000_000,
        "journal_trade_id": 301,
        "journal_cache_position_id": "P-LEGACY-301",
        "journal_declared_position_mode": "HEDGING",
        "journal_position_mode_source": "runner_config",
        "journal_opening_client_order_id": "O-20261017-120000-001-AT11-1",
        "journal_opening_venue_order_id": "987654321",
        "journal_direction": "LONG",
        "journal_quantity": "0.010",
        "journal_entry_price": "67123.5",
        "journal_identity_revision": 7,
    }
    values.update(overrides)
    return IdentityRepairObservationRequest(**values)


def test_canonical_proof_is_stable_across_decimal_and_receipt_time_formatting():
    first = _request()
    repeated = _request(
        cache_quantity="0.01",
        reported_quantity="0.01000",
        cache_entry_price="67123.5",
        reported_entry_price="67123.500",
        reported_observed_at_ns=first.reported_observed_at_ns + 50,
        readiness_evidence_received_at_ns=first.readiness_evidence_received_at_ns + 100,
    )

    assert first.evidence_snapshot == repeated.evidence_snapshot
    assert first.evidence_snapshot_hash == repeated.evidence_snapshot_hash
    assert first.candidate_fingerprint == repeated.candidate_fingerprint
    assert first.evidence_snapshot_hash.startswith("sha256:")
    assert first.candidate_fingerprint.startswith("sha256:")


def test_material_proof_change_advances_hash_and_candidate_fingerprint():
    original = _request()
    changed = _request(cache_quantity="0.02", reported_quantity="0.02")

    assert changed.evidence_snapshot_hash != original.evidence_snapshot_hash
    assert changed.candidate_fingerprint != original.candidate_fingerprint


def test_hash_framing_is_stable_for_unicode_and_multiple_native_reports():
    request = _request(
        manager_strategy_id="策略-α",
        provenance=("NATIVE", "NATIVE"),
    )

    assert request.evidence_snapshot_hash == (
        "sha256:678c548a043f655949a3cdb4f8f7f224"
        "ceb163aa9fdbac5654d95ed80dbde592"
    )
    assert request.candidate_fingerprint == (
        "sha256:9aeeaa976f0362fb4c19c25c438ca267"
        "9475d65ad97878f5020482b7958bba6c"
    )


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("manager_strategy_id", ""),
        ("cache_position_id", "P-OTHER"),
        ("cache_direction", "FLAT"),
        ("cache_quantity", "0"),
        ("reported_quantity", "NaN"),
        ("reported_entry_price", "Infinity"),
        ("outcome", "COMPLETE_EMPTY"),
        ("health", "DEGRADED"),
        ("provenance", ("SYNTHETIC",)),
        ("journal_trade_id", True),
        ("journal_trade_id", 2**63),
        ("journal_cache_position_id", "BTCUSDT-PERP.BINANCE-LONG"),
        ("journal_identity_revision", 0),
        ("journal_identity_revision", 2**63),
        ("request_generation", True),
        ("cache_quantity", "1000000000000000000"),
        ("reported_entry_price", "1.1234567890123"),
    ),
)
def test_observation_request_rejects_non_native_incomplete_or_non_mismatch_proof(field, value):
    with pytest.raises((TypeError, ValueError)):
        _request(**{field: value})


def test_scope_conflicts_remain_representable_for_database_hard_block_classification():
    request = _request(
        cache_direction="SHORT",
        journal_declared_position_mode="NETTING",
        journal_position_mode_source="cache_inference",
        journal_opening_client_order_id="O-OTHER",
    )

    assert request.evidence_snapshot["cache_direction"] == "SHORT"
    assert request.evidence_snapshot["journal_declared_position_mode"] == "NETTING"
    assert request.evidence_snapshot["journal_position_mode_source"] == "cache_inference"
    assert request.evidence_snapshot["journal_opening_client_order_id"] == "O-OTHER"


def test_receipt_metadata_does_not_change_material_hash():
    original = _request()
    later = _request(
        request_id="58bbdf8b-88f5-4b24-a4c9-370af991a111",
        request_generation=13,
        mode_source_generation=13,
        mode_source_timestamp_ns=original.mode_source_timestamp_ns + 10,
        requested_at_ns=original.requested_at_ns + 10,
        reported_observed_at_ns=original.reported_observed_at_ns + 10,
        completed_at_ns=original.completed_at_ns + 10,
        readiness_evidence_received_at_ns=original.readiness_evidence_received_at_ns + 10,
        deadline_ns=original.deadline_ns + 10,
    )

    assert later.evidence_snapshot_hash == original.evidence_snapshot_hash
    assert later.candidate_fingerprint == original.candidate_fingerprint


def test_record_observation_calls_only_versioned_database_function_and_validates_result():
    request = _request()
    expected = {
        "repair_id": 41,
        "candidate_version": 1,
        "observation_sequence": 1,
        "occurrence_count": 1,
        "lifecycle_state": "detected",
        "evidence_snapshot_hash": request.evidence_snapshot_hash,
        "candidate_fingerprint": request.candidate_fingerprint,
    }
    conn = _Conn(result=(expected,))

    result = record_identity_repair_observation(conn, request)

    assert result == expected
    assert conn.commits == 1
    assert conn.rollbacks == 0
    sql, params = conn.cursor_obj.calls[0]
    assert "SELECT public.record_reconciliation_identity_repair_observation(" in sql
    assert "INSERT INTO reconciliation_identity_repairs" not in sql
    assert "UPDATE live_trades" not in sql
    assert params == (request.to_database_payload_json(),)


def test_record_observation_requires_non_autocommit_and_rolls_back_invalid_result():
    request = _request()
    auto = _Conn(result=({},), autocommit=True)

    with pytest.raises(RuntimeError, match="autocommit must be disabled"):
        record_identity_repair_observation(auto, request)

    assert auto.cursor_obj.calls == []

    malformed = _Conn(result=({"repair_id": 41},))
    with pytest.raises(RuntimeError, match="invalid result"):
        record_identity_repair_observation(malformed, request)

    assert malformed.commits == 0
    assert malformed.rollbacks == 1


def test_frozen_request_is_revalidated_before_database_use():
    request = _request()
    object.__setattr__(request, "provenance", ("SYNTHETIC",))
    conn = _Conn(result=({},))

    with pytest.raises(ValueError, match="raw-native"):
        record_identity_repair_observation(conn, request)

    assert conn.cursor_obj.calls == []
