# DEPLOY-A re-prove results (2026-07-02)

## I-1b never-drop safety lane — CONFIG-VERIFIED LIVE on all 6
Every strategy boots: `Set MAX_ORDER_SUBMIT_SAFETY_RATE (buffering never-drop lane): 50/00:00:01;
throttle_exempt_reduce_only=False` (+ I-1c standard lane 30/00:00:01). The dual-throttler lane is
present in the compiled i1b RiskEngine (introspection: max_order_submit_safety_rate=50/00:00:01,
throttle_exempt_reduce_only=True default overridden to False by config). Full saturation-burst
proof DEFERRED (operator: non-destructive path).

## I-2 case-insensitive command claim/dispatch — PROVEN LIVE (non-destructive)
Injected an UPPERCASE `FORCE_EXIT` (id=51, payload {"tradeid":"all"}) on the FLAT at-v11-ho —
the exact verb+payload that FAILED pre-fix (id=36, status=failed, stuck queued = the 06-21
"no handler" bug). Post-fix result:
- `[NUIBridge] force_exit claimed id=51 → publishing commands.exec.at_v11_ho_binance_nt` (bridge
  `lower(command) IN (...)` claimed the uppercase row — pre-fix it was skipped).
- `[cmd-lifecycle] force_exit command_id=51: already flat, nothing to close` (dispatched to the
  handler — NOT "no handler registered").
- Final: status=done, lifecycle_state=completed, next_action="No open position matched — nothing
  to close." ZERO positions touched (at-v11 flat by design of the test).
Apples-to-apples id=36 (failed, pre-fix) vs id=51 (done, post-fix). Evidence:
I2_reprove_before_after.txt, I2_reprove_bridge_log.txt.

## Deferred (operator decision — destructive)
- Full Halt+Flat + autonomous kill-switch fan-out CLOSE on every strategy (liquidates S8's 6 positions).
- Saturated standard-lane burst proof for I-1b (needs a controlled order-flood setup).
