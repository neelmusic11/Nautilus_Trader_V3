"""B-004 — parity core + artifact emitter (offline half).

Proves the LD-22 strict-equality assertion and the B-004 artifact format
(data range, alias, gate decisions, entries/exits, PnL delta, command) without
nautilus. The live BacktestEngine run that feeds REAL traces in defers to
Re-Arm; this locks the comparison logic + artifact shape so that run is just
"plug two real traces into a proven emitter."
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.migration._parity_trace import (
    ParityTrace,
    assert_ld22_equality,
    build_parity_artifact,
    write_parity_artifact,
)


def _trace(realised=10.0, equity=410.0, gates=(("d", 1),), entries=(("e", 1),), exits=(("x", 1),)):
    return ParityTrace(
        gate_decisions=gates,
        entry_events=entries,
        exit_events=exits,
        realised_pnl=realised,
        unrealised_pnl=0.0,
        final_equity=equity,
        starting_balance_usdt=400.0,
    )


def test_identical_traces_pass_ld22_and_artifact_records_pass():
    a, b = _trace(), _trace()
    assert_ld22_equality(a, b)  # no raise
    art = build_parity_artifact(a, b, alias="demo", data_range="2026-06-08..2026-06-11 5m", command="ntv3 ...")
    assert art["ld22_pass"] is True
    assert art["ld22_failure_reason"] == ""
    assert art["deltas"]["gate_decisions_match"] is True
    # required B-004 fields present
    for k in ("alias", "data_range", "command", "tolerance_bp", "v1", "v2", "deltas"):
        assert k in art, k


def test_pnl_drift_beyond_1bp_fails_and_is_recorded():
    a = _trace(realised=10.0, equity=410.0)
    b = _trace(realised=10.0 + 5.0, equity=415.0)  # 5 USDT drift on ~400 denom = ~125 bp
    with pytest.raises(AssertionError, match="LD-22"):
        assert_ld22_equality(a, b)
    art = build_parity_artifact(a, b, alias="demo", data_range="r", command="c")
    assert art["ld22_pass"] is False
    assert "LD-22" in art["ld22_failure_reason"]
    assert art["deltas"]["realised_pnl_drift"] == pytest.approx(5.0)


def test_gate_decision_mismatch_is_detected():
    a = _trace(gates=(("d", 1),))
    b = _trace(gates=(("d", 2),))
    art = build_parity_artifact(a, b, alias="demo", data_range="r", command="c")
    assert art["ld22_pass"] is False
    assert art["deltas"]["gate_decisions_match"] is False


def test_starting_balance_disagreement_is_loud():
    a = _trace()
    b = ParityTrace((), (), (), 0.0, 0.0, 400.0, 500.0)
    with pytest.raises(AssertionError, match="starting_balance_usdt disagrees"):
        assert_ld22_equality(a, ParityTrace(a.gate_decisions, a.entry_events, a.exit_events,
                                            a.realised_pnl, a.unrealised_pnl, a.final_equity, 500.0))


def test_write_parity_artifact_emits_json_and_markdown(tmp_path: Path):
    a, b = _trace(), _trace()
    art = build_parity_artifact(a, b, alias="s6-at-v11-ho", data_range="30d 5m", command="ntv3 strategy parity s6")
    out = tmp_path / "parity" / "s6.json"
    written = write_parity_artifact(art, out)
    assert written == out and out.is_file()
    loaded = json.loads(out.read_text(encoding="utf-8"))
    assert loaded["alias"] == "s6-at-v11-ho"
    # markdown sibling exists + carries the required evidence
    md = out.with_suffix(".md").read_text(encoding="utf-8")
    assert "s6-at-v11-ho" in md and "PASS" in md and "30d 5m" in md
    assert "gate decisions" in md and "entry events" in md and "exit events" in md
