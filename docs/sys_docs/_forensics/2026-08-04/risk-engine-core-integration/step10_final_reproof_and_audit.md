# Step 10 Final Re-Proof And Audit

timestamp_utc: 2026-08-04T14:55:00Z
runner_image: `nt-v3-nautilus-runner:risk-i1b-7305c77-dirty-dd10823307a1`
image_id: `sha256:b238ed2f70be431bfbaaec164815035e50ff65d796b672823c87cf1a6274dc8f`

## NautilusTrader Docs Cross-Check

Official docs checked:

- `https://nautilustrader.io/docs/latest/concepts/execution/`
- `https://nautilustrader.io/docs/python-api-latest/config.html#nautilus_trader.config.RiskEngineConfig`

Validation result:

- Upstream docs place `RiskEngine` on submit/modify paths and state that cancel/query commands do not pass through it.
- Upstream docs list standard checks including submit/modify rate limits and `ACTIVE`/`HALTED`/`REDUCING` trading-state restrictions.
- Upstream `RiskEngineConfig` public API documents the existing standard fields: `bypass`, `max_order_submit_rate`, `max_order_modify_rate`, `max_notional_per_order`, and `debug`.
- NT-V3 safety-lane fields are therefore an NT-V3 extension and were validated for backward-compatible config construction, runtime logging, metadata surfacing, and image-level import.

## Before / After Proof Table

| Requirement | Evidence | Result |
|---|---|---|
| Standard entry over-rate is still denied | `step7_image_core_safety_lane_tests_pass.txt` | PASS |
| Safety-tagged order survives saturated standard submit throttle | `step7_image_core_safety_lane_tests_pass.txt`; canary synthetic burst in `step8_ns4dca_canary_synthetic_safety_burst.txt` | PASS |
| Safety-tagged SDK close is tagged and observable | `step7_image_ntv3_i4_h1_order_events_tags_tests_manager_reqs.txt`; `step5_ntv3_sdk_safety_tag_tests.txt` | PASS |
| Safety-tagged hard-floor branch is tagged and observable | `step7_image_ns_phase_i_discriminator_tests.txt`; `step7_image_ns_i4_h1_order_events_tags_tests.txt` | PASS |
| `HALTED` still denies safety orders | `step7_image_core_safety_lane_tests_pass.txt` | PASS |
| Mixed lists do not piggyback through the safety lane | `step7_image_core_safety_lane_tests_pass.txt` | PASS |
| Backlog thresholds escalate as designed | `step7_image_core_safety_lane_tests_pass.txt`; canary synthetic burst shows warning/critical/max state flags | PASS |
| Active fleet runs rebuilt image and safety config | `step9_fleet_images_health_after.txt`; `step9_fleet_pg_risk_metadata_after.txt`; `step9_adversarial_rollout_checks.txt` | PASS |
| No risk-engine rollout stop condition observed | `step9_adversarial_rollout_checks.txt`; `step9_fleet_post_monitor_order_events.txt` | PASS |

## Live-System Boundary

No deliberate real-exchange order flood was performed. The saturated-throttle proof was run in image-level tests and a controlled in-container synthetic canary burst which exercised the installed `nautilus_trader` package without placing Binance orders.

Post-rollout live/demo observation found one S3 `tags={safety}` order lifecycle in `order_events` after rollout:

- `SUBMITTED`
- `ACCEPTED`
- `FILLED`

There were no denied or rejected order events in the same monitor query, and no `-1003`, safety backlog critical/max, unknown risk-key, or `MAX_ORDER_SUBMIT_RATE` safety-denial signatures in the fleet log audit.

## Residual Observations

- `nt-v3-ns4dca-ctl` still emits `Cannot subscribe to BinanceFuturesMarkPriceUpdate for SPOT account types`; this is outside the risk-engine integration.
- Several futures strategies emit duplicate mark-price subscription warnings after restart; these were not risk-engine denials and did not trip the rollout stop criteria.
