"""Self-parity demo run — STUB (B1.T4 scaffold).

Runs ``_demo_parity_strategy`` TWICE through ``_parity_harness.ParityRunner``
against the tiny synthetic catalog committed at ``tests/migration/data/``,
then calls ``assert_ld22_equality`` on the two traces. Drift must be zero
(same code, same data → deterministic).

This is the §5.1.8 mini-acceptance gate test: "first parity run end-to-end
green" interpreted as self-parity per locked decision D1.

STATUS: SCAFFOLD STUB — un-populated. The single test in this file MUST
fail loudly when the scaffold is incomplete (per
``feedback_skip_in_acceptance_gates_is_silent_failure.md``); the test
does NOT use ``pytest.skip`` / ``pytest.xfail``.
"""
from __future__ import annotations

import pytest

from tests.migration._parity_harness import (
    ParityRunner,
    assert_ld22_equality,
)


def test_demo_self_parity_zero_drift() -> None:
    """Self-parity gate: demo strategy run twice must produce identical traces.

    Currently STUB — raises NotImplementedError because the harness is not
    yet implemented. When the implementation lands, this test:

    1. Instantiates ``ParityRunner(DemoParityStrategy, demo_config, catalog_path)``.
    2. Runs it twice → trace_a, trace_b.
    3. Calls ``assert_ld22_equality(trace_a, trace_b)`` — must raise nothing.

    Expected first-run shape:
    - gate_decisions: non-empty list (one entry per bar per recorded gate)
    - entry_events: [] (demo stub alpha emits no orders)
    - exit_events: []
    - final_pnl: 0.0
    - final_equity: == starting equity
    """
    # The stubs raise NotImplementedError on construction; this catches
    # the scaffold-incomplete state and fails the test loudly until the
    # harness ships.
    with pytest.raises(NotImplementedError):
        runner = ParityRunner(None, None, None)
        runner.run()
    pytest.fail(
        "B1.T4 scaffold is incomplete: tests/migration/_parity_harness.py "
        "must be implemented before this test passes. See "
        "~/.claude/projects/-home-neelesh/memory/project_b1_t4_handover.md "
        "for the locked architecture and the next-session pickup brief.",
    )
