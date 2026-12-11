"""PF3.2 static/non-live restart and desired-state contract tests."""

from __future__ import annotations

from nui.manager import commands


def _evaluate():
    evaluate = getattr(commands, "evaluate_lifecycle_control", None)
    assert callable(evaluate), "PF3.2 lifecycle evaluator is not implemented"
    return evaluate


def test_start_from_offline_is_supervisor_owned() -> None:
    result = _evaluate()(
        "start",
        observed_state="offline",
        supervisor_owned=True,
    )

    assert result == {
        "outcome": "queued",
        "desired_state": "RUNNING",
        "dispatch_owner": "supervisor",
        "dispatch": "start_offline_runner",
        "entry_ready": False,
    }


def test_start_from_offline_is_denied_to_a_manager_direct_dispatcher() -> None:
    result = _evaluate()(
        "start",
        observed_state="offline",
        supervisor_owned=False,
    )

    assert result["outcome"] == "failed"
    assert result["reason"] == "supervisor_required"
    assert result["entry_ready"] is False


def test_durable_stop_fences_restart_without_flattening_or_history_deletion() -> None:
    result = _evaluate()(
        "stop",
        observed_state="running",
        restart_policy="unless-stopped",
    )

    assert result == {
        "outcome": "queued",
        "desired_state": "STOPPED",
        "restart_fenced": True,
        "auto_restart_allowed": False,
        "flatten": False,
        "history_deleted": False,
    }


def test_resume_and_restart_require_fresh_complete_reconciliation() -> None:
    evaluate = _evaluate()
    resume = evaluate(
        "resume",
        observed_state="paused",
        reconciliation_complete=False,
        gates_current=True,
    )
    restart = evaluate(
        "restart",
        observed_state="stopped",
        reconciliation_complete=True,
        gates_current=False,
        uncertain_commands=1,
    )

    assert resume["outcome"] == "failed"
    assert resume["reason"] == "reconciliation_incomplete"
    assert resume["entry_ready"] is False
    assert restart["outcome"] == "failed"
    assert restart["reason"] == "fresh_gates_required"
    assert restart["entry_ready"] is False


def test_unknown_observation_is_not_treated_as_stopped() -> None:
    result = _evaluate()("start", observed_state="unrecognized", supervisor_owned=True)

    assert result == {
        "outcome": "failed",
        "reason": "invalid_observed_state",
        "entry_ready": False,
    }


def test_restart_reconciles_before_entry_readiness() -> None:
    result = _evaluate()(
        "restart",
        observed_state="stopped",
        reconciliation_complete=True,
        gates_current=True,
        uncertain_commands=0,
    )

    assert result == {
        "outcome": "queued",
        "desired_state": "RUNNING",
        "dispatch": "restart_after_reconciliation",
        "entry_ready": True,
        "reconcile_before_entries": True,
    }
