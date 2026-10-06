"""Restart drawdown is explicit and never weakens lifetime high-water safety."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))

import kill_switch_daemon as daemon


CAPITAL = {
    "equity": 750.0,
    "peak": 1200.0,
    "initial_equity": 1000.0,
    "peak_seeded_at": 1.0,
}


def test_lifetime_high_water_drawdown_is_unchanged_by_restart_baseline():
    evidence = daemon.build_drawdown_evidence(
        "strategy_1",
        CAPITAL,
        {
            "event_id": "event-1",
            "state": "ESTABLISHED",
            "source": "operator",
            "baseline_equity": 800.0,
            "established_at": 123.0,
        },
    )
    assert evidence["lifetime_high_water"]["drawdown"] == pytest.approx(-0.375)
    assert evidence["container_restart"]["drawdown"] == pytest.approx(-0.0625)


def test_established_restart_baseline_uses_first_post_restart_snapshot():
    restart = {
        "event_id": "event-57",
        "state": "ESTABLISHED",
        "source": "auto_remediation",
        "baseline_equity": 1000.0,
        "established_at": 456.0,
    }
    evidence = daemon.build_drawdown_evidence("strategy_1", CAPITAL, restart)
    value = evidence["container_restart"]
    assert value["basis"] == "container_restart"
    assert value["event_id"] == "event-57"
    assert value["source"] == "auto_remediation"
    assert value["established_at"] == 456.0
    assert value["drawdown"] == pytest.approx(-0.25)


@pytest.mark.parametrize(
    "restart",
    [
        None,
        {"event_id": "e1", "state": "PENDING", "baseline_equity": None},
        {"event_id": "e2", "state": "EXPIRED", "baseline_equity": None},
        {"event_id": "e3", "state": "FAILED", "baseline_equity": None},
        {"event_id": "e4", "state": "ESTABLISHED", "baseline_equity": math.nan},
        {"event_id": "e5", "state": "ESTABLISHED", "baseline_equity": 0.0},
    ],
)
def test_pending_missing_malformed_or_expired_baseline_is_not_zero(restart):
    evidence = daemon.build_drawdown_evidence("strategy_1", CAPITAL, restart)
    value = evidence["container_restart"]
    assert value["available"] is False
    assert value["drawdown"] is None
    assert value["state"] != "ESTABLISHED" or value["reason"] == "malformed_baseline"


def test_operator_approval_is_separate_and_legacy_metadata_is_not_authority():
    evidence = daemon.build_drawdown_evidence("strategy_1", CAPITAL, None)
    operator = evidence["operator_approval"]
    assert operator == {
        "basis": "operator_approval",
        "available": False,
        "drawdown": None,
        "state": "UNAVAILABLE",
        "reason": "no_typed_operator_baseline",
    }
    source = (RELAY_DIR / "kill_switch_daemon.py").read_text(encoding="utf-8")
    assert "remediation_baseline_equity" not in source
    assert "remediation_drawdown_since_restart" not in source


def test_typed_reader_selects_latest_event_across_every_state():
    source = (RELAY_DIR / "queries.py").read_text(encoding="utf-8")
    block = source[source.index("def get_restart_drawdown_states") : source.index("def get_strategy_mode")]
    assert "DISTINCT ON (strategy_id)" in block
    assert "ORDER BY strategy_id, requested_at DESC, id DESC" in block
    assert "state IN" not in block
    assert "baseline_equity" in block


def test_config_change_skip_paths_do_not_weaken_lifetime_drawdown():
    source = (RELAY_DIR / "kill_switch_daemon.py").read_text(encoding="utf-8")
    assert "INITIAL_SANITY_PCT" not in source
    assert "peak_vs_initial" not in source
