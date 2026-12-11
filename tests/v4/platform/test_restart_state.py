"""PF3.2 static/non-live restart and desired-state contract tests."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types


REPO = Path(__file__).resolve().parents[3]
COMMANDS_SOURCE = REPO / "nui/manager/commands.py"


def _load_static_commands():
    """Load the PF3.2 pure seam without requiring the runtime dependency graph."""
    module_name = "nui.manager._pf32_static_commands_restart"
    fastapi_stub = types.ModuleType("fastapi")

    class HTTPException(Exception):
        def __init__(self, status_code=None, detail=None):
            self.status_code = status_code
            self.detail = detail
            super().__init__(detail)

    fastapi_stub.HTTPException = HTTPException
    db_stub = types.ModuleType("nui.manager.db")
    db_stub.get_db = lambda: None
    previous = {
        key: sys.modules.get(key) for key in ("fastapi", "nui.manager.db", module_name)
    }
    sys.modules["fastapi"] = fastapi_stub
    sys.modules["nui.manager.db"] = db_stub
    try:
        spec = importlib.util.spec_from_file_location(module_name, COMMANDS_SOURCE)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        for key, value in previous.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value


commands = _load_static_commands()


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
