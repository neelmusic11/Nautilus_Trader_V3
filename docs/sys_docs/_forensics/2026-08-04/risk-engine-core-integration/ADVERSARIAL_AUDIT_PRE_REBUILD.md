# Risk Engine Core Integration - Adversarial Audit Pre-Rebuild

Timestamp: 2026-08-04

Scope:
- NT-V3 source risk engine, SDK writers, manager risk/rejection routes.
- Nautilus_Strategies runner contract and active strategy YAML risk contracts.
- Current running NT-V3 strategy containers and live PG metadata/tag evidence.

No rebuild or restart was performed.

## Tests Added Or Tightened

- Added `tests/test_risk_engine_source_contract.py` with rebuild-independent checks for:
  - no `command.command_id` access in `engine.pyx`;
  - conservative `SubmitOrderList` safety classification;
  - non-safety backlog block before safety-lane enqueue;
  - backlog thresholds checked after safety-lane enqueue;
  - `config.py`, `engine.pxd`, and `engine.pyx` backlog contract alignment;
  - Nautilus_Strategies runner allowed/required live risk keys;
  - active strategy YAMLs declaring the full safety/backlog risk contract.
- Tightened `/home/neelesh/Nautilus_Strategies/tests/test_runner_nt_core_build_mode.py` so the "full" risk contract includes the four backlog keys and non-demo/non-testnet live mode rejects configs missing any safety/backlog key.

## Source Fix From Audit

Finding: `_handle_safety_backlog_thresholds()` was called before safety enqueue. That could delay warning/critical/max logs by one safety command because the inspected qsize did not include the command that just crossed the threshold.

Fix: `RiskEngine._execution_gateway()` now sends to `_order_submit_safety_throttler` first, then evaluates `_handle_safety_backlog_thresholds(command)` against the post-send queue size.

Evidence:
- Red test before fix: `adversarial_backlog_threshold_order_red.txt` -> 1 failed.
- Final source audit: `adversarial_source_contract_tests_final.txt` -> 12 passed.

## Passing Evidence

- Nautilus_Strategies runner + Phase I discriminator sweep:
  - `adversarial_ns_focused_tests_final.txt` -> 51 passed.
- NT-V3 order-events tags, SDK safety tags, risk route, source contract sweep:
  - `adversarial_ntv3_writer_route_tests_final.txt` -> 41 passed.
  - `adversarial_source_contract_tests_final.txt` -> 12 passed.
- Live DB order-event tags are present and used:
  - `adversarial_live_order_event_tag_counts.txt` -> `hard_floor=308`, `safety=540`.

## Failing Evidence

- Compiled core safety-lane tests still fail before rebuild:
  - `adversarial_core_safety_lane_pre_rebuild_final.txt` -> 5 failed, 5 passed.
- Failure mode:
  - loaded `RiskEngine` has no `_order_submit_safety_throttler`;
  - loaded `RiskEngine` has no `_safety_backlog_*` attributes;
  - safety-tagged orders are still denied by the stale compiled extension in the local `.venv`.

This is expected before Step 7 because NT-core is Cython-compiled. Source edits to `.pyx` and `.pxd` do not change the imported `.so` until rebuild.

## Runtime Cross-Check

All active strategy containers currently load:

`/opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/risk/engine.cpython-312-x86_64-linux-gnu.so`

Runtime config probe evidence:
- `adversarial_runtime_all_strategy_config_probe.txt`

Observed in every active strategy container:
- `max_order_submit_safety_rate`: present, default `50/00:00:01`;
- `throttle_exempt_reduce_only`: present, default `False`;
- `safety_backlog_warning_threshold`: absent;
- `safety_backlog_critical_threshold`: absent;
- `safety_backlog_max_threshold`: absent.

Live metadata evidence:
- `adversarial_live_config_risk_metadata.txt`

Current PG metadata has `config_risk_max_order_submit_safety_rate` and `config_risk_throttle_exempt_reduce_only`, but no `config_risk_safety_backlog_*` rows yet. That is consistent with no strategy restart after the YAML/runner metadata changes.

Log evidence:
- S8/S11/S3 emitted `MAX_ORDER_SUBMIT_RATE`, `ORDER_SUBMIT_SAFETY_THROTTLER`, and `MAX_ORDER_SUBMIT_SAFETY_RATE` startup lines in the last 24h.
- S4/S5/S6 did not emit matching lines in the available 7-day grep output, but runtime probing still confirms the same compiled-engine shape.

## Residual Risks

1. The current running NT-V3 system is not executing the edited backlog-control source. It is still on the pre-rebuild compiled engine.
2. The local core safety tests cannot pass until a rebuild/runtime-equivalent test image loads the patched `.pyx`/`.pxd` source.
3. `safety_backlog_max_threshold` blocks new non-safety submits while safety drains, but it intentionally does not drop safety commands. This preserves protective-order integrity but does not hard-cap memory growth if a protective-order runaway continues.
4. `max_notional_per_order: {}` remains a demo-mode placeholder in active YAMLs. Non-demo/non-testnet live mode rejects empty caps, so these configs must not be treated as real-capital live-safe until per-instrument caps are populated.
5. Current live proof is observational only. The live fleet shows old safety-lane startup support and order-event safety tags, but it does not prove the new mixed-list hardening or backlog controls until Step 7 rebuild and Step 8 canary restart.

## Gate For Next Step

Proceed to Step 7 only after accepting the current source state:
- source and contract tests pass pre-rebuild;
- compiled core tests fail only because the old extension is loaded;
- runtime containers are confirmed stale for backlog controls.

Step 7 must rebuild the runner image from the exact source state and run `nautilus_core/tests/unit_tests/risk/test_engine_safety_lane.py` in the rebuilt/runtime-equivalent environment before any fleet restart.
