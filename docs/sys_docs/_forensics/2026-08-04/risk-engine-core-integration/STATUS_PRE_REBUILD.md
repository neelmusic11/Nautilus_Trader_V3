Risk Engine Core Integration status at 2026-08-04T17:28:24+04:00

Implemented Steps 2-6 source/config/test changes without rebuilding or restarting.
Passing pre-rebuild focused tests:
- Step 2 runner contract: 4 passed, 34 deselected.
- Step 5 Nautilus_Strategies discriminator: 9 passed.
- Step 5/6 NT-V3 SDK/tag/observability selected suite: 21 passed, 22 deselected.
- Full Step 6 order-events tag suite: 18 passed.
- Adversarial Nautilus_Strategies focused sweep after runner hardening: 51 passed.
- Adversarial NT-V3 writer/route focused sweep after source hardening: 41 passed.
- Rebuild-independent risk-engine source contract audit: 12 passed.
- Docs cross-check NT-V3 validation after adding upstream documented-field guard: 54 passed.
- Docs cross-check Nautilus_Strategies validation: 51 passed.

Pre-rebuild core status:
nautilus_core/.venv loads existing compiled RiskEngine extension, not the edited .pyx source. The core safety-lane suite currently reports 5 failures because the loaded extension lacks _order_submit_safety_throttler/_safety_backlog_* attributes and still denies safety-tagged orders. This is recorded in focused_tests_steps2_6_pre_rebuild.txt, adversarial_core_safety_lane_pre_rebuild_final.txt, and docs_crosscheck_core_pre_rebuild_validation.txt.

Runtime cross-check:
All six active strategy containers load /opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/risk/engine.cpython-312-x86_64-linux-gnu.so. They expose max_order_submit_safety_rate and throttle_exempt_reduce_only, but do not expose safety_backlog_warning_threshold, safety_backlog_critical_threshold, or safety_backlog_max_threshold before rebuild/restart. The live PG metadata table contains config_risk_max_order_submit_safety_rate and config_risk_throttle_exempt_reduce_only rows, but no config_risk_safety_backlog_* rows yet.

No runner image rebuild and no fleet/container restart were performed.
