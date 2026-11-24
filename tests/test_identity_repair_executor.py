from __future__ import annotations

import json

import pytest

from nui.sdk.identity_repair_executor import IdentityRepairApplyRequest
from nui.sdk.identity_repair_executor import apply_identity_repair
from nui.sdk.identity_repair_executor import ClaimIdentityRepairCommandRequest
from nui.sdk.identity_repair_executor import ClaimIdentityRepairVerificationRequest
from nui.sdk.identity_repair_executor import FinalizeIdentityRepairVerificationRequest
from nui.sdk.identity_repair_executor import claim_identity_repair_command
from nui.sdk.identity_repair_executor import claim_identity_repair_verification
from nui.sdk.identity_repair_executor import finalize_identity_repair_verification
from nui.sdk.identity_repair_executor import RecoverIdentityRepairCommandRequest
from nui.sdk.identity_repair_executor import recover_identity_repair_command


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


def _receipt(**overrides):
    values = {
        "request_id": "9bddadc9-6eb4-4af1-bc9b-822f96847510",
        "client_id": "BINANCE",
        "account_id": "BINANCE-001",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "position_mode": "HEDGING",
        "outcome": "COMPLETE",
        "health": "HEALTHY",
        "provenance": ["NATIVE"],
        "reported_position_id": "NEW-POSITION-ID",
        "position_side": "LONG",
        "quantity": "0.010",
        "reported_entry_price": "67123.5",
        "request_generation": 12,
        "mode_source_generation": 12,
        "mode_source_timestamp_ns": 1_760_000_000_000_100_000,
        "report_observed_at_ns": 1_760_000_000_000_200_000,
        "completed_at_ns": 1_760_000_000_000_300_000,
        "received_at_ns": 1_760_000_000_001_000_000,
        "requested_at_ns": 1_760_000_000_000_000_000,
        "deadline_ns": 1_760_000_005_000_000_000,
        "freshness_ns": 5_000_000_000,
        "evidence_snapshot_hash": "sha256:evidence",
    }
    values.update(overrides)
    return values


def _request(**overrides) -> IdentityRepairApplyRequest:
    values = {
        "repair_id": 41,
        "expected_candidate_version": 3,
        "expected_evidence_snapshot_hash": "sha256:evidence",
        "expected_candidate_fingerprint": "sha256:candidate",
        "expected_journal_identity_revision": 7,
        "expected_current_cache_position_id": "OLD-POSITION-ID",
        "proposed_cache_position_id": "NEW-POSITION-ID",
        "actor": "operator:alice",
        "command_id": 912,
        "command_lease_id": "7fbc9f5f7d314bc1",
        "readiness_receipt": _receipt(),
    }
    values.update(overrides)
    return IdentityRepairApplyRequest(**values)


def test_apply_identity_repair_calls_only_the_dedicated_database_function():
    expected = {
        "repair_id": 41,
        "journal_trade_id": 301,
        "previous_cache_position_id": "OLD-POSITION-ID",
        "cache_position_id": "NEW-POSITION-ID",
        "identity_revision": 8,
        "candidate_version": 3,
        "evidence_snapshot_hash": "sha256:evidence",
        "lifecycle_state": "pending_verification",
    }
    conn = _Conn(result=(expected,))

    result = apply_identity_repair(conn, _request())

    assert result == expected
    assert conn.commits == 1
    assert conn.rollbacks == 0
    assert len(conn.cursor_obj.calls) == 1
    sql, params = conn.cursor_obj.calls[0]
    assert "SELECT public.apply_reconciliation_identity_repair(" in sql
    assert "UPDATE live_trades" not in sql
    assert params[:10] == (
        41,
        3,
        "sha256:evidence",
        "sha256:candidate",
        7,
        "OLD-POSITION-ID",
        "NEW-POSITION-ID",
        "operator:alice",
        912,
        "7fbc9f5f7d314bc1",
    )
    assert json.loads(params[10]) == _request().readiness_receipt


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("repair_id", True),
        ("repair_id", 0),
        ("expected_candidate_version", -1),
        ("expected_journal_identity_revision", False),
        ("command_id", 0),
        ("command_lease_id", ""),
        ("expected_evidence_snapshot_hash", ""),
        ("expected_candidate_fingerprint", " "),
        ("expected_current_cache_position_id", ""),
        ("proposed_cache_position_id", "OLD-POSITION-ID"),
        ("actor", ""),
        ("readiness_receipt", {}),
    ),
)
def test_apply_identity_repair_rejects_malformed_or_unattributed_requests(field, value):
    conn = _Conn(result=({},))

    with pytest.raises((TypeError, ValueError)):
        apply_identity_repair(conn, _request(**{field: value}))

    assert conn.cursor_obj.calls == []
    assert conn.commits == 0
    assert conn.rollbacks == 0


def test_apply_identity_repair_rolls_back_and_reraises_database_failure():
    failure = RuntimeError("simulated serialization failure")
    conn = _Conn(error=failure)

    with pytest.raises(RuntimeError, match="serialization failure"):
        apply_identity_repair(conn, _request())

    assert conn.commits == 0
    assert conn.rollbacks == 1


def test_apply_identity_repair_rejects_autocommit_before_database_execution():
    conn = _Conn(result=({},), autocommit=True)

    with pytest.raises(RuntimeError, match="autocommit must be disabled"):
        apply_identity_repair(conn, _request())

    assert conn.cursor_obj.calls == []
    assert conn.commits == 0
    assert conn.rollbacks == 0


def test_apply_identity_repair_rejects_missing_or_malformed_database_result():
    for result in (None, (), (None,), ("not-json",), ([],)):
        conn = _Conn(result=result)
        with pytest.raises(RuntimeError, match="invalid result"):
            apply_identity_repair(conn, _request())
        assert conn.commits == 0
        assert conn.rollbacks == 1


def test_apply_identity_repair_revalidates_a_defensive_receipt_copy():
    request = _request()
    request.readiness_receipt.clear()
    conn = _Conn(result=({},))

    with pytest.raises(ValueError, match="receipt is incomplete"):
        apply_identity_repair(conn, request)

    assert conn.cursor_obj.calls == []


@pytest.mark.parametrize(
    "result",
    (
        {
            "repair_id": 41,
            "journal_trade_id": 301,
            "previous_cache_position_id": "WRONG",
            "cache_position_id": "NEW-POSITION-ID",
            "identity_revision": 8,
            "candidate_version": 3,
            "evidence_snapshot_hash": "sha256:evidence",
            "lifecycle_state": "pending_verification",
        },
        {
            "repair_id": 41,
            "journal_trade_id": 301,
            "previous_cache_position_id": "OLD-POSITION-ID",
            "cache_position_id": "NEW-POSITION-ID",
            "identity_revision": 9,
            "candidate_version": 3,
            "evidence_snapshot_hash": "sha256:evidence",
            "lifecycle_state": "pending_verification",
        },
    ),
)
def test_apply_identity_repair_requires_exact_old_identity_and_revision_increment(result):
    conn = _Conn(result=(result,))
    with pytest.raises(RuntimeError, match="invalid result"):
        apply_identity_repair(conn, _request())
    assert conn.commits == 0
    assert conn.rollbacks == 1


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("repair_id", 41.0),
        ("candidate_version", 3.0),
        ("candidate_version", True),
        ("candidate_version", 4),
        ("evidence_snapshot_hash", "sha256:other"),
        ("evidence_snapshot_hash", 7),
    ),
)
def test_apply_identity_repair_requires_exact_returned_proof_identity(field, value):
    result = {
        "repair_id": 41,
        "journal_trade_id": 301,
        "previous_cache_position_id": "OLD-POSITION-ID",
        "cache_position_id": "NEW-POSITION-ID",
        "identity_revision": 8,
        "candidate_version": 3,
        "evidence_snapshot_hash": "sha256:evidence",
        "lifecycle_state": "pending_verification",
    }
    result[field] = value
    conn = _Conn(result=(result,))

    with pytest.raises(RuntimeError, match="invalid result"):
        apply_identity_repair(conn, _request())

    assert conn.commits == 0
    assert conn.rollbacks == 1


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("client_id", ""),
        ("account_id", " "),
        ("position_mode", "UNKNOWN"),
        ("outcome", "COMPLETE_EMPTY"),
        ("health", "DEGRADED"),
        ("provenance", ["DERIVED"]),
        ("provenance", []),
        ("position_side", "FLAT"),
        ("quantity", "0"),
        ("quantity", "nan"),
        ("reported_entry_price", "0"),
        ("reported_entry_price", "nan"),
        ("request_generation", True),
        ("freshness_ns", 0),
        ("mode_source_timestamp_ns", -1),
    ),
)
def test_apply_identity_repair_rejects_semantically_invalid_receipt(field, value):
    receipt = _receipt(**{field: value})
    with pytest.raises((TypeError, ValueError)):
        _request(readiness_receipt=receipt)


def test_apply_identity_repair_rejects_wrong_target_or_timestamp_order():
    with pytest.raises(ValueError, match="reported identity"):
        _request(readiness_receipt=_receipt(reported_position_id="OTHER-POSITION"))

    with pytest.raises(ValueError, match="timestamp order"):
        _request(
            readiness_receipt=_receipt(
                report_observed_at_ns=1_760_000_000_000_050_000,
                mode_source_timestamp_ns=1_760_000_000_000_100_000,
            ),
        )


def test_apply_identity_repair_accepts_late_joiner_mode_sample_within_freshness():
    request = _request(
        readiness_receipt=_receipt(
            mode_source_timestamp_ns=1_760_000_000_000_000_000,
            requested_at_ns=1_760_000_000_000_150_000,
        ),
    )
    assert request.readiness_receipt["requested_at_ns"] > request.readiness_receipt[
        "mode_source_timestamp_ns"
    ]


def test_apply_identity_repair_rejects_stale_mode_sample_independently():
    with pytest.raises(ValueError, match="freshness"):
        _request(
            readiness_receipt=_receipt(
                mode_source_timestamp_ns=1_760_000_000_000_000_000,
                received_at_ns=1_760_000_006_000_000_001,
                completed_at_ns=1_760_000_005_999_999_999,
                report_observed_at_ns=1_760_000_005_999_999_998,
                requested_at_ns=1_760_000_005_999_999_997,
                deadline_ns=1_760_000_010_000_000_000,
            ),
        )


def _claim_request(**overrides) -> ClaimIdentityRepairCommandRequest:
    values = {
        "command_id": 912,
        "lease_id": "7fbc9f5f7d314bc1",
        "lease_seconds": 30.0,
    }
    values.update(overrides)
    return ClaimIdentityRepairCommandRequest(**values)


def _claim_result(**overrides):
    values = {
        "command_id": 912,
        "lease_id": "7fbc9f5f7d314bc1",
        "lease_expires_ts": 4_000_000_000.0,
        "actor": "operator:alice",
        "actor_principal": "identity_repair_executor",
        "repair_id": 41,
        "candidate_version": 3,
        "manager_strategy_id": "manager-strategy",
        "nt_strategy_id": "strategy-1",
        "venue": "BINANCE",
        "client_id": "BINANCE",
        "account_id": "BINANCE-001",
        "position_mode": "HEDGING",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "cache_position_id": "OLD-POSITION-ID",
        "opening_order_id": "O-123",
    }
    values.update(overrides)
    return values


def test_claim_identity_repair_command_calls_only_dedicated_claim_function():
    conn = _Conn(result=(_claim_result(),))

    result = claim_identity_repair_command(conn, _claim_request())

    assert result.command_id == 912
    assert result.lease_id == "7fbc9f5f7d314bc1"
    assert result.actor == "operator:alice"
    assert result.repair_id == 41
    assert result.candidate_version == 3
    assert result.manager_strategy_id == "manager-strategy"
    assert result.nt_strategy_id == "strategy-1"
    assert result.venue == "BINANCE"
    assert result.client_id == "BINANCE"
    assert result.account_id == "BINANCE-001"
    assert result.position_mode == "HEDGING"
    assert result.instrument_id == "BTCUSDT-PERP.BINANCE"
    assert result.cache_position_id == "OLD-POSITION-ID"
    assert result.opening_order_id == "O-123"
    assert conn.commits == 1
    assert conn.rollbacks == 0
    assert len(conn.cursor_obj.calls) == 1
    sql, params = conn.cursor_obj.calls[0]
    assert "SELECT public.claim_reconciliation_identity_repair_command(" in sql
    assert params == (912, "7fbc9f5f7d314bc1", 30.0)
    assert all(token not in sql.upper() for token in (" UPDATE ", "INSERT ", "DELETE "))


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("contract_version", True),
        ("contract_version", 2),
        ("command_id", True),
        ("command_id", 0),
        ("lease_id", ""),
        ("lease_id", "x" * 257),
        ("lease_seconds", True),
        ("lease_seconds", 0),
        ("lease_seconds", float("inf")),
        ("lease_seconds", 300.1),
    ),
)
def test_claim_request_rejects_invalid_exact_claim_inputs(field, value):
    with pytest.raises((TypeError, ValueError)):
        _claim_request(**{field: value})


def test_claim_identity_repair_command_rejects_autocommit_and_wrong_request_before_sql():
    conn = _Conn(result=(_claim_result(),), autocommit=True)
    with pytest.raises(RuntimeError, match="autocommit must be disabled"):
        claim_identity_repair_command(conn, _claim_request())
    assert conn.cursor_obj.calls == []

    good_conn = _Conn(result=(_claim_result(),))
    with pytest.raises(TypeError, match="exact ClaimIdentityRepairCommandRequest"):
        claim_identity_repair_command(good_conn, object())
    assert good_conn.cursor_obj.calls == []


@pytest.mark.parametrize(
    "result",
    (
        {"command_id": 912},
        _claim_result(command_id=True),
        _claim_result(lease_id="other"),
        _claim_result(lease_expires_ts=float("inf")),
        _claim_result(lease_expires_ts=1.0),
        _claim_result(actor=""),
        _claim_result(repair_id=True),
        _claim_result(candidate_version=0),
        _claim_result(manager_strategy_id=""),
        _claim_result(nt_strategy_id=" "),
        _claim_result(venue=1),
        _claim_result(client_id=""),
        _claim_result(account_id=None),
        _claim_result(position_mode="UNKNOWN"),
        _claim_result(instrument_id=""),
        _claim_result(cache_position_id=False),
        _claim_result(opening_order_id=""),
        _claim_result(extra="unexpected"),
    ),
)
def test_claim_identity_repair_command_rolls_back_invalid_database_proof(result):
    conn = _Conn(result=(result,))
    with pytest.raises(RuntimeError, match="invalid claim result"):
        claim_identity_repair_command(conn, _claim_request())
    assert conn.commits == 0
    assert conn.rollbacks == 1


def test_claim_identity_repair_command_rolls_back_and_reraises_database_failure():
    failure = RuntimeError("simulated claim failure")
    conn = _Conn(error=failure)
    with pytest.raises(RuntimeError, match="simulated claim failure"):
        claim_identity_repair_command(conn, _claim_request())
    assert conn.commits == 0
    assert conn.rollbacks == 1


def _verification_claim_result(**overrides):
    values = {
        "command_id": 912,
        "lease_id": "verify-7fbc9f5f7d314bc1",
        "lease_expires_ts": 4_000_000_000.0,
        "verification_attempt": 1,
        "repair_id": 41,
        "candidate_version": 3,
        "actor": "operator:alice",
        "manager_strategy_id": "manager-strategy",
        "nt_strategy_id": "strategy-1",
        "venue": "BINANCE",
        "client_id": "BINANCE",
        "account_id": "BINANCE-001",
        "position_mode": "HEDGING",
        "position_side": "LONG",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "cache_position_id": "NEW-POSITION-ID",
        "opening_order_id": "O-123",
        "identity_revision": 8,
    }
    values.update(overrides)
    return values


def test_claim_identity_repair_verification_uses_exact_executor_function():
    request = ClaimIdentityRepairVerificationRequest(
        command_id=912,
        lease_id="verify-7fbc9f5f7d314bc1",
        lease_seconds=30,
    )
    conn = _Conn(result=(_verification_claim_result(),))

    result = claim_identity_repair_verification(conn, request)

    assert result.command_id == 912
    assert result.verification_attempt == 1
    assert result.cache_position_id == "NEW-POSITION-ID"
    assert result.identity_revision == 8
    assert conn.commits == 1
    sql, params = conn.cursor_obj.calls[0]
    assert "SELECT public.claim_reconciliation_identity_repair_verification(" in sql
    assert params == (912, "verify-7fbc9f5f7d314bc1", 30)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("contract_version", True),
        ("contract_version", 2),
        ("command_id", 0),
        ("lease_id", ""),
        ("lease_seconds", 0),
        ("lease_seconds", 301),
    ),
)
def test_verification_claim_request_is_exact_and_bounded(field, value):
    values = {
        "command_id": 912,
        "lease_id": "verify-7fbc9f5f7d314bc1",
        "lease_seconds": 30,
    }
    values[field] = value
    with pytest.raises((TypeError, ValueError)):
        ClaimIdentityRepairVerificationRequest(**values)


def _verification_receipt(**overrides):
    values = _receipt(
        evidence_snapshot_hash="sha256:postcommit",
        reported_position_id="NEW-POSITION-ID",
    )
    values.update(
        {
            "committed_position_id": "NEW-POSITION-ID",
            "same_side_report_ids": ["NEW-POSITION-ID"],
            "reported_position_mode": "HEDGING",
            "manager_strategy_id": "S8",
            "nt_strategy_id": "Strategy-S8",
            "venue": "BINANCE",
            "opening_order_id": "O-20261010-040008-NT-S8-1",
            "raw_reports": [
                {
                    "account_id": "BINANCE-001",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "position_side": "LONG",
                    "quantity": "0.010",
                    "venue_position_id": "NEW-POSITION-ID",
                    "ts_last": 1_760_000_000_000_200_000,
                    "ts_init": 1_760_000_000_000_250_000,
                },
            ],
        },
    )
    values.update(overrides)
    return values


@pytest.mark.parametrize(
    ("outcome", "expected_state"),
    (("verified", "verified"), ("failed", "failed"), ("unproven", "pending")),
)
def test_finalize_identity_repair_verification_uses_dedicated_function(outcome, expected_state):
    reported_id = "OTHER-POSITION-ID" if outcome == "failed" else "NEW-POSITION-ID"
    request = FinalizeIdentityRepairVerificationRequest(
        command_id=912,
        lease_id="verify-7fbc9f5f7d314bc1",
        verification_attempt=1,
        outcome=outcome,
        readiness_receipt=_verification_receipt(
            same_side_report_ids=[reported_id],
            reported_position_id=reported_id,
            raw_reports=[
                {
                    **_verification_receipt()["raw_reports"][0],
                    "venue_position_id": reported_id,
                },
            ],
        ),
        error_detail="inconclusive" if outcome == "unproven" else "",
    )
    expected = {
        "command_id": 912,
        "repair_id": 41,
        "candidate_version": 3,
        "verification_state": expected_state,
        "verification_attempts": 1,
        "lifecycle_state": (
            "pending_verification" if outcome == "unproven" else
            "operator_repaired" if outcome == "verified" else
            "verification_failed"
        ),
    }
    conn = _Conn(result=(expected,))

    result = finalize_identity_repair_verification(conn, request)

    assert result == expected
    assert conn.commits == 1
    sql, params = conn.cursor_obj.calls[0]
    assert "SELECT public.finalize_reconciliation_identity_repair_verification(" in sql
    assert params[:5] == (
        912,
        "verify-7fbc9f5f7d314bc1",
        1,
        outcome,
        request.error_detail,
    )
    assert json.loads(params[5]) == request.readiness_receipt


def test_finalize_verification_rejects_ambiguous_terminal_evidence_before_sql():
    with pytest.raises(ValueError, match="exactly one same-side report"):
        FinalizeIdentityRepairVerificationRequest(
            command_id=912,
            lease_id="verify-7fbc9f5f7d314bc1",
            verification_attempt=1,
            outcome="verified",
            readiness_receipt=_verification_receipt(
                same_side_report_ids=["NEW-POSITION-ID", "OTHER-POSITION-ID"],
            ),
        )


def test_finalize_failed_verification_rejects_committed_id_on_opposite_side():
    receipt = _verification_receipt(
        reported_position_id="OTHER-POSITION-ID",
        same_side_report_ids=["OTHER-POSITION-ID"],
        raw_reports=[
            {
                **_verification_receipt()["raw_reports"][0],
                "venue_position_id": "OTHER-POSITION-ID",
            },
            {
                **_verification_receipt()["raw_reports"][0],
                "position_side": "SHORT",
                "venue_position_id": "NEW-POSITION-ID",
            },
        ],
        provenance=["NATIVE", "NATIVE"],
    )

    with pytest.raises(ValueError, match="committed identity remains present"):
        FinalizeIdentityRepairVerificationRequest(
            command_id=912,
            lease_id="verify-7fbc9f5f7d314bc1",
            verification_attempt=1,
            outcome="failed",
            readiness_receipt=receipt,
        )


@pytest.mark.parametrize(
    ("mutate", "expected"),
    (
        (lambda receipt: receipt.pop("request_generation"), "incomplete"),
        (lambda receipt: receipt.__setitem__("request_generation", 1.5), "positive"),
        (lambda receipt: receipt.__setitem__("raw_reports", []), "raw report"),
        (
            lambda receipt: receipt["raw_reports"][0].__setitem__("quantity", "0"),
            "positive",
        ),
        (
            lambda receipt: receipt["raw_reports"][0].__setitem__(
                "venue_position_id",
                "OTHER-POSITION-ID",
            ),
            "same-side",
        ),
    ),
)
def test_finalize_terminal_verification_rejects_sparse_or_forged_native_receipt(
    mutate,
    expected,
):
    receipt = _verification_receipt()
    mutate(receipt)

    with pytest.raises((TypeError, ValueError), match=expected):
        FinalizeIdentityRepairVerificationRequest(
            command_id=912,
            lease_id="verify-7fbc9f5f7d314bc1",
            verification_attempt=1,
            outcome="verified",
            readiness_receipt=receipt,
        )


def test_finalize_verification_allows_ambiguous_evidence_only_as_unproven():
    request = FinalizeIdentityRepairVerificationRequest(
        command_id=912,
        lease_id="verify-7fbc9f5f7d314bc1",
        verification_attempt=1,
        outcome="unproven",
        readiness_receipt=_verification_receipt(
            same_side_report_ids=["NEW-POSITION-ID", "OTHER-POSITION-ID"],
        ),
        error_detail="ambiguous_same_side_identity",
    )
    assert request.outcome == "unproven"


def test_finalize_verification_allows_correlated_degraded_terminal_as_unproven():
    request = FinalizeIdentityRepairVerificationRequest(
        command_id=912,
        lease_id="verify-7fbc9f5f7d314bc1",
        verification_attempt=1,
        outcome="unproven",
        readiness_receipt=_verification_receipt(
            outcome="DEGRADED",
            health="UNHEALTHY",
            provenance=[],
            reported_position_id="",
            same_side_report_ids=[],
        ),
        error_detail="degraded_core_terminal",
    )

    assert request.outcome == "unproven"
    assert request.readiness_receipt["same_side_report_ids"] == []


def test_finalize_fifth_unproven_attempt_accepts_manual_review_result():
    request = FinalizeIdentityRepairVerificationRequest(
        command_id=912,
        lease_id="verify-7fbc9f5f7d314bc1",
        verification_attempt=5,
        outcome="unproven",
        readiness_receipt=_verification_receipt(same_side_report_ids=[]),
        error_detail="still_unproven",
    )
    expected = {
        "command_id": 912,
        "repair_id": 41,
        "candidate_version": 3,
        "verification_state": "manual_review_required",
        "verification_attempts": 5,
        "lifecycle_state": "pending_verification",
    }
    conn = _Conn(result=(expected,))

    assert finalize_identity_repair_verification(conn, request) == expected
    assert conn.commits == 1


def test_finalize_verification_rejects_wrong_attempt_result_before_commit():
    request = FinalizeIdentityRepairVerificationRequest(
        command_id=912,
        lease_id="verify-7fbc9f5f7d314bc1",
        verification_attempt=2,
        outcome="unproven",
        readiness_receipt=_verification_receipt(same_side_report_ids=[]),
        error_detail="still_unproven",
    )
    conn = _Conn(result=({
        "command_id": 912,
        "repair_id": 41,
        "candidate_version": 3,
        "verification_state": "pending",
        "verification_attempts": 1,
        "lifecycle_state": "pending_verification",
    },))

    with pytest.raises(RuntimeError, match="invalid verification result"):
        finalize_identity_repair_verification(conn, request)

    assert conn.commits == 0
    assert conn.rollbacks == 1


@pytest.mark.parametrize(
    ("stage", "command_status", "verification_state", "candidate_lifecycle"),
    (
        ("apply", "failed", None, "needs_decision"),
        ("verification", "done", "manual_review_required", "pending_verification"),
    ),
)
def test_recover_identity_repair_command_uses_one_exact_owner_function(
    stage, command_status, verification_state, candidate_lifecycle
):
    expected = {
        "command_id": 912,
        "repair_id": 41,
        "recovery_stage": stage,
        "command_status": command_status,
        "verification_state": verification_state,
        "candidate_lifecycle": candidate_lifecycle,
    }
    conn = _Conn(result=(expected,))

    result = recover_identity_repair_command(
        conn,
        RecoverIdentityRepairCommandRequest(command_id=912),
    )

    assert result == expected
    assert conn.commits == 1
    sql, params = conn.cursor_obj.calls[0]
    assert "SELECT public.recover_reconciliation_identity_repair_command(%s)" in sql
    assert params == (912,)


@pytest.mark.parametrize("command_id", (True, 0, -1))
def test_recovery_request_rejects_nonpositive_exact_ids(command_id):
    with pytest.raises(TypeError):
        RecoverIdentityRepairCommandRequest(command_id=command_id)
