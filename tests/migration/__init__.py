"""Phase B.1.T4 — parity test scaffold.

Per canonical plan §5.1.4 (LD-22, LD-34):

  ``tests/migration/_parity_harness.py`` — Pytest fixture that runs both v1
  and v2 strategy code against the last 30d catalog, records per-bar gate
  decisions + entry/exit timestamps + PnL, asserts the LD-22 strict
  equality rules: per-bar gate decisions match 100% + every entry/exit
  timestamp+symbol+side matches + PnL within 1bp on last 30d.

  ``tests/migration/test_<strategy>_parity.py`` — per-strategy template.

Phase B.1 mini-acceptance gate (§5.1.8): "Parity harness scaffolded on
``demo_strategy`` template; first parity run end-to-end green (B1.T4 done)."

STATUS: SCAFFOLD STUB — handover state. See
``~/.claude/projects/-home-neelesh/memory/project_b1_t4_handover.md`` for
the locked architecture decisions + acceptance criteria the next session
picks up.
"""
