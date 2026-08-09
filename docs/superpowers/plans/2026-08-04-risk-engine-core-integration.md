# Risk Engine Core Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `verification-before-completion` before claiming completion. This is a high-risk live-trading integration plan. Execute tasks sequentially unless a task explicitly says evidence gathering can run in parallel.

**Goal:** Bring the NT-V3 core RiskEngine safety-order lane from partially implemented to operationally proven, documented, observable, and safe for live fleet rollout.

**Architecture:** NT-core owns the pre-trade RiskEngine. Nautilus_Strategies owns live YAML contracts, strategy-side safety tags, and `nui/sdk` command close paths. NT-core is compiled into `nt-v3-nautilus-runner`, so core changes require rebuild and fleet restart. Strategy, SDK, and config changes are bind-mounted and require strategy restart.

**Primary design document analyzed:** `docs/dev_plan/16_PHASE_I_OPERATOR_CONTROL_SAFETY_ORDER_INTEGRITY.md`

**Current truth as of 2026-08-04:**
- The source document is partly stale. It describes I-1b as future at `docs/dev_plan/16_PHASE_I_OPERATOR_CONTROL_SAFETY_ORDER_INTEGRITY.md:39`, while NT-core now has `max_order_submit_safety_rate` and `throttle_exempt_reduce_only` in `nautilus_core/nautilus_trader/risk/config.py:31`.
- NT-core creates a second buffering safety throttler named `ORDER_SUBMIT_SAFETY_THROTTLER` in `nautilus_core/nautilus_trader/risk/engine.pyx:161`.
- Safety detection keys on `tags` containing `"safety"` and optionally on `reduce_only` when `throttle_exempt_reduce_only` is enabled in `nautilus_core/nautilus_trader/risk/engine.pyx:1153`.
- Routing occurs after `HALTED` and `REDUCING` checks, then safety commands use the buffering lane while other submits use the standard drop-mode lane in `nautilus_core/nautilus_trader/risk/engine.pyx:1217`.
- Live strategy nodes instantiate `LiveRiskEngineConfig(**risk_engine_values)` in `Nautilus_Strategies/strategies/run.py:2040`; `LiveRiskEngineConfig` inherits the core `RiskEngineConfig`, so the safety-lane keys are constructor-compatible in live mode.
- `run.py` already allows `max_order_submit_safety_rate` and `throttle_exempt_reduce_only` in `_ALLOWED_RISK_ENGINE_KEYS`, and surfaces both values to metadata with default-aware fallbacks.
- `run.py` currently requires only `max_order_submit_rate`, `max_order_modify_rate`, and `max_notional_per_order` for non-demo/non-testnet live mode. It does not yet require the two safety-lane keys.
- The current `strategies.d/*.yml` service overlays for S3/S4/S5/S6/S8/S11 pass `--demo`, so `run.py`'s non-demo live fail-fast risk-key gate is not exercised by those compose commands. The config work still matters for auditability and future real-capital mode.
- Hard-floor stop orders are tagged with `["hard_floor", "safety"]` in `Nautilus_Strategies/strategies/shared/hard_floor_stop.py:156` and `:167`.
- SDK close/reduce paths stamp `tags=["safety"]` in `nui/sdk/client.py:2470` and `:2613`.
- S3/S4/S5/S6/S8/S11 configs still only declare the stopgap `max_order_submit_rate: "30/00:00:01"` inside `nt.risk_engine` and do not explicitly declare `max_order_modify_rate`, `max_notional_per_order`, `max_order_submit_safety_rate`, or `throttle_exempt_reduce_only`; S8 evidence is `Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/strategy_config.yaml:29`.

## Bottlenecks And Potential Issues

1. **Documentation drift:** The historical doc still reads like I-1b is future. This can lead operators to believe only the 30/s stopgap is active.
2. **Implicit risk config contract:** The core default safety lane is active, but strategy YAMLs do not explicitly declare the full risk envelope. They currently omit `max_order_modify_rate`, `max_notional_per_order`, `max_order_submit_safety_rate`, and `throttle_exempt_reduce_only`.
3. **Mixed `SubmitOrderList` bypass risk:** Current `_is_safety_command` returns true when any leg in a list is safety-tagged. A mixed entry plus safety list can route the whole list through the safety lane.
4. **Current test suite preserves the mixed-list risk:** `test_order_list_with_safety_leg_not_denied_when_over_rate` currently asserts that the whole mixed list rides the safety lane. That test must be replaced, not kept.
5. **Unbounded safety backlog:** The safety lane is intentionally buffer-mode and never-drop, but current code only logs when qsize exceeds 100. A runaway can consume memory and delay real protective orders.
6. **Venue aggregate rate limits:** Local never-drop behavior does not protect against Binance account/IP `-1003` if drained safety traffic plus normal traffic exceeds venue limits.
7. **Safety tag coverage regression:** Current hard-floor and SDK paths are tagged, but future protective paths can regress unless tests enforce the cross-process contract.
8. **State semantics:** Safety orders must not bypass `TradingState.HALTED`; reducing mode must allow genuine risk-down orders but deny risk-up orders.
9. **Observability/schema gap:** Failed-entry reporting is tag-aware in `nui/manager/routers/reports.py`, but `nui/manager/routers/risk.py`'s rejection endpoint currently does not select or classify `tags`. Any operator surface using that endpoint can still miss the safety distinction.
10. **Mode-sensitive validation gap:** The compose overlays pass `--demo`, so `run.py`'s non-demo live required-key gate does not protect the current demo fleet from implicit defaults.
11. **Rebuild/restart logistics:** NT-core changes require rebuilding `nt-v3-nautilus-runner` and restarting the fleet. Strategy and SDK changes are bind-mounted but still need coordinated restarts.
12. **Operational proof gap:** Existing unit tests prove the current safety-lane behavior, including the mixed-list behavior that must change. Proof after hardening must demonstrate no safety-tagged protective close is denied by `MAX_ORDER_SUBMIT_RATE` during a saturated submit window.

## Sequential Plan

### Step 1 - Freeze Evidence And Mark The Design Status

- [x] Add a short status note to `docs/dev_plan/16_PHASE_I_OPERATOR_CONTROL_SAFETY_ORDER_INTEGRITY.md` that points to this plan and says I-1b is present in current source but not fully operationally proven.
- [x] Capture commit SHAs for both repos:
  - `git -C /home/neelesh/NT-V3 rev-parse HEAD`
  - `git -C /home/neelesh/Nautilus_Strategies rev-parse HEAD`
- [x] Capture live config inventory:
  - `rg -n "risk_engine:|max_order_submit_rate|max_order_modify_rate|max_notional_per_order|max_order_submit_safety_rate|throttle_exempt_reduce_only|bypass:" /home/neelesh/Nautilus_Strategies/strategies -g '*.yaml' -g '*.yml'`
- [x] Save the evidence under `docs/sys_docs/_forensics/2026-08-04/risk-engine-core-integration/`.

**Exit criteria:** Evidence file exists with source SHAs, active configs, and a statement that the previous doc is a historical design record.

### Step 2 - Make The Risk Config Contract Explicit

- [x] Add explicit risk-engine keys to active strategy YAMLs S3, S4, S5, S6, S8, and S11:
  - `max_order_submit_rate: "30/00:00:01"`
  - `max_order_modify_rate: "30/00:00:01"` unless a lower per-strategy value is chosen
  - `max_notional_per_order: {...}` with non-empty per-instrument caps for any non-demo real-capital run
  - `max_order_submit_safety_rate: "50/00:00:01"`
  - `throttle_exempt_reduce_only: false`
- [x] Keep `bypass: false`.
- [x] Update comments so `30/s` is no longer described as the only stopgap. It is now the standard lane cap; the safety lane is the durable protective-order path.
- [x] Decide whether demo/S1/S17/S99 configs should be updated or explicitly exempted in the evidence file. Do not call them live-safe if they still depend on defaults.
- [x] Update `/home/neelesh/Nautilus_Strategies/strategies/run.py` so non-demo/non-testnet live mode requires `max_order_submit_safety_rate` and `throttle_exempt_reduce_only` in `_REQUIRED_LIVE_RISK_KEYS`, in addition to the existing required keys.
- [x] Add a runner-contract test that proves missing `max_order_submit_safety_rate` or `throttle_exempt_reduce_only` fails only in non-demo/non-testnet live mode, while demo mode still starts if the operator intentionally permits defaults.

**Exit criteria:** Startup metadata logs `risk_max_order_submit_rate`, `risk_max_order_modify_rate`, `risk_max_notional_per_order`, `risk_max_order_submit_safety_rate`, and `risk_throttle_exempt_reduce_only` for every strategy. Missing safety keys fail non-demo/non-testnet live startup.

### Step 3 - Close The Mixed Order List Risk

- [x] Add a core unit test proving a mixed `SubmitOrderList` containing any risk-increasing non-safety order cannot piggyback through the safety lane.
- [x] Pick the implementation rule:
  - Conservative first change: classify a list as safety only when every order in the list is safety-tagged or allowed by `throttle_exempt_reduce_only`.
  - Only choose list splitting if Nautilus order-list semantics permit splitting without breaking linked order ids, OCO/OTO behavior, parent/child linkage, or atomic submission expectations.
- [x] Implement the rule in `_is_safety_command` and adjacent handling if list splitting is selected.
- [x] Replace or invert `test_order_list_with_safety_leg_not_denied_when_over_rate`; its current assertion preserves the bypass risk and must not survive unchanged.
- [x] Add a safety-only list test proving every tagged leg still uses the safety lane after the mixed-list hardening.
- [x] Keep the current `HALTED` denial behavior for both `SubmitOrder` and `SubmitOrderList`.

**Exit criteria:** A mixed list cannot be used to evade the standard submit throttle. Existing safety-only lists still buffer and drain.

### Step 4 - Add Backlog Safety Controls

- [x] Replace alert-only backlog handling with explicit controls:
  - warning threshold, default 50
  - critical threshold, default 100
  - maximum safety backlog, default 250 or lower after venue-rate analysis
- [x] When critical is crossed, emit a structured event or log field that includes strategy id, instrument id if available, command id, qsize, and oldest queued age if available.
- [x] When maximum is crossed, do not silently drop. Escalate to operator control: halt strategy, trip a circuit breaker, or reject new non-safety submits while safety drains. The exact behavior must be chosen before live deployment.
- [x] If new backlog thresholds are configurable, add them to `RiskEngineConfig`, `LiveRiskEngineConfig` inheritance coverage, `run.py` `_ALLOWED_RISK_ENGINE_KEYS`, startup metadata, and live-mode config validation as appropriate.
- [x] Add unit tests for threshold crossing, reset after drain, and critical escalation.

**Exit criteria:** A runaway cannot grow an invisible unbounded safety queue, and the chosen failure mode preserves protective order integrity.

### Step 5 - Lock The Safety Tag Contract

- [x] Reuse and extend existing tests rather than duplicating coverage blindly:
  - `Nautilus_Strategies/strategies/tests/test_phase_i_discriminator.py`
  - `Nautilus_Strategies/tests/test_i4_h1_order_events_tags.py`
  - NT-V3 SDK safety-tag contract tests if present
- [x] Add or extend contract tests that assert `SAFETY_ORDER_TAG == "safety"` in both NT-V3 SDK and Nautilus_Strategies shared code.
- [x] Add or extend tests that hard-floor futures and spot branches stamp `["hard_floor", "safety"]`.
- [x] Add or extend tests that SDK `close_position`, `close_all`, force-exit, and reduce paths stamp `["safety"]` plus `cmd:<id>` where relevant.
- [x] Audit all other protective or emergency close submitters with:
  - `rg -n "submit_order|close_position|close_all|reduce_position|stop_market|stop_limit|reduce_only" /home/neelesh/Nautilus_Strategies/strategies /home/neelesh/NT-V3/nui/sdk`
- [x] Any safety-class order missing the tag must be fixed before rebuild.

**Exit criteria:** Safety classification no longer relies on order type or reduce-only status, and new untagged protective paths fail tests.

### Step 6 - Validate Observability And Schema

- [x] Confirm `order_events.tags` exists in the live DB schema.
- [x] Confirm `pg_trade_writer.py` still downgrades gracefully only when the column is absent, and that production is not relying on downgrade mode.
- [x] Confirm NUI failed-order panels classify safety issues by the `tags` field through `nui/manager/routers/reports.py`.
- [x] Update or explicitly de-scope `nui/manager/routers/risk.py`'s `/risk/rejections` endpoint. Today it does not select `tags`, so it cannot classify safety denials unless patched.
- [x] Add a report/API test for a denied or queued safety order with `tags=["safety"]`.
- [x] Add a log query to the runbook:
  - `rg -n "ORDER_SUBMIT_SAFETY_THROTTLER|MAX_ORDER_SUBMIT_SAFETY_RATE|Safety order-submit lane backlog|MAX_ORDER_SUBMIT_RATE" <logs>`

**Exit criteria:** Operators can distinguish normal entry throttle drops from safety-order queueing or denial without reading raw core logs.

### Step 7 - Rebuild The Runner Image

- [x] Build a new `nt-v3-nautilus-runner` image from the exact NT-V3 source SHA captured in Step 1.
- [x] Use `runner/Dockerfile` in `local` build mode unless a release wheel is intentionally staged:
  - `docker build -t nt-v3-nautilus-runner:risk-i1b-$(git rev-parse --short HEAD) -f runner/Dockerfile --build-arg NT_CORE_BUILD_MODE=local --build-arg NTV3_BUILD_COMMIT=$(git rev-parse HEAD) .`
- [x] Store the image tag and build log in the forensics directory.
- [x] Before fleet restart, run focused tests in the same environment used to build the image:
  - `python -m pytest -q nautilus_core/tests/unit_tests/risk/test_engine_safety_lane.py`
  - `python -m pytest -q /home/neelesh/Nautilus_Strategies/strategies/tests/test_phase_i_discriminator.py`
  - `python -m pytest -q /home/neelesh/Nautilus_Strategies/tests/test_i4_h1_order_events_tags.py`
- [x] If native Cython imports make local tests impossible outside the image, run the same tests inside the new runner image and record the exact command.
- [x] Smoke-check the image imports the patched config:
  - `docker run --rm nt-v3-nautilus-runner:<tag> python -c "from nautilus_trader.config import LiveRiskEngineConfig; c=LiveRiskEngineConfig(); print(c.max_order_submit_safety_rate, c.throttle_exempt_reduce_only)"`

**Exit criteria:** The rebuilt image contains the safety-lane code and all focused tests pass in the runtime-equivalent environment.

### Step 8 - Canary Restart And Health Gate

- [x] Restart one lower-risk strategy first using the declared compose mode. Current overlays pass `--demo`; do not describe the canary as real-capital proof unless the service command is changed and approved for non-demo live.
- [x] Wait for healthy startup and confirm logs show:
  - `bypass:false`
  - `Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01`
  - `Set MAX_ORDER_SUBMIT_SAFETY_RATE`
  - `throttle_exempt_reduce_only=False`
- [x] Confirm no config warning about ignored or unknown risk-engine keys.
- [x] Run a controlled safety-order burst in sandbox/dry-run or the approved live-safe test path.
- [x] Hold the rest of the fleet until the canary has no safety denial, no unbounded backlog, and no venue `-1003`.

**Exit criteria:** Canary proves the actual runner image and config contract, not just source tests.

### Step 9 - Fleet Rollout

- [x] Restart the remaining strategy containers with rate-aware serialization:
  - `./scripts/fleet-restart.sh --rate-aware --recreate`
- [x] After each strategy restarts, verify the same log gates as Step 8.
- [x] Monitor aggregate order rate across the account during rollout.
- [x] Stop rollout if any strategy emits safety backlog critical alerts, `MAX_ORDER_SUBMIT_RATE` denial for a `safety` tag, `-1003`, or missing risk metadata.

**Exit criteria:** Every active strategy is on the rebuilt runner image, has explicit safety-lane config, and reports healthy risk metadata.

### Step 10 - Live Re-Proof And Runbook Update

- [x] Create final evidence that a safety-tagged protective order survives a saturated standard submit throttle.
- [x] Record a before/after table:
  - standard entry over-rate is still denied
  - safety-tagged hard-floor order is buffered, not denied
  - safety-tagged SDK close is buffered, not denied
  - `HALTED` still denies safety orders
  - mixed lists do not piggyback
  - backlog thresholds escalate as designed
- [x] Update the operator runbook with rollback steps:
  - revert to previous runner image tag
  - revert YAML config if needed
  - restart only affected strategies
  - query logs for safety denials after rollback
- [x] Update the original Phase I document with a final status and link to the evidence directory.

**Exit criteria:** The integration is implemented, rebuilt, restarted, live-verified, and auditable.

**Final evidence note (2026-08-04):** saturated-throttle proof was completed in image-level tests and controlled in-container synthetic canary execution. The active demo fleet was rebuilt, canaried, rolled out, and monitored; one S3 `tags={safety}` order lifecycle was observed as submitted, accepted, and filled after rollout. No deliberate real-exchange order flood was performed.

## Deployable Follow-Up Phase - 2026-08-07

**Phase completed:** Manager-only risk/NUI contract cleanup. This phase did not change core RiskEngine throttling, strategy configs, or strategy containers.

**Scope shipped:**

- Restored an auditable `_seed_nui_metadata_baseline()` source-contract shim in `nui/manager/manager.py` after the real implementation had been extracted to `nui/manager/helpers.py`. The shim keeps canonical baseline keys visible in manager source and delegates to the helper, whose insert path remains `ON CONFLICT(strategy_id, key) DO NOTHING`.
- Renamed the portfolio risk/capital KPI labels in `nui/manager/static/v3/components/v3_app.jsx` from `Allocated capital` / `Capital available` to `Allocated equity` / `Allocated free`, keeping `Venue margin` as the venue-wallet label.
- Rebuilt `nui/manager/static/v3/dist/v3_app.js`.

**Verification evidence:**

- Red test before patch: `pytest tests/test_p1_wave_2_3.py -v` failed 4 tests: metadata baseline source contract, label contract, and compiled bundle label contract.
- Green focused suite after patch: `pytest tests/test_p1_wave_2_3.py tests/test_risk_engine_source_contract.py tests/test_nui_recovery_ui_static.py tests/test_frontend_build.py -v` returned `50 passed, 1 skipped`.
- Frontend build: `npm run build` in `nui/manager/static/v3` compiled 2 files successfully.
- Deployment: `docker compose build manager && docker compose up -d --force-recreate manager`.
- Deployed image: `nt-v3-manager:latest a990f7cc2c03`.
- Deployed health: `nt-v3-manager Up ... (healthy) 127.0.0.1:8096->8095/tcp`; `curl -fsS http://127.0.0.1:8096/api/v1/healthz` returned `{"ok":true,...}`.
- Requested live restart/deploy sync on 2026-08-07: `docker compose build manager && docker compose up -d --force-recreate manager` recreated `nt-v3-manager`; the container reached `healthy` after 6 seconds on `127.0.0.1:8096->8095/tcp`, image id `4bd61d521ea8`, and `/api/v1/healthz` returned `{"ok":true,"pg_poll_age_s":1.3}`.
- GitHub sync on 2026-08-07: committed deployed manager/recovery/risk changes as `97b3472` (`Deploy NUI recovery and risk controls`) and pushed `main` to `origin/main` (`05f5a50..97b3472`).
- UI verification screenshots: `/home/neelesh/NT-V3/tmp/screenshots/RiskEnginePhase/allocated_labels_deploy/001_visit_portfolio.png` through `/home/neelesh/NT-V3/tmp/screenshots/RiskEnginePhase/allocated_labels_deploy/005_new_tab_visit_portfolio.png`.
- UI verification note: the already-open browser tab retained the old JS runtime, but the deployed HTTP bundle and a fresh browser tab both showed `Allocated equity`, `Allocated free`, and `Venue margin`.

**Next session pickup:**

Start from the manager deployed state above. Do not restart strategy containers unless the next phase changes NT-core, strategy YAML, SDK submitters, or runtime risk metadata. Recommended next deployable phase is to improve the live Risk Engine observability surface on the Health page:

1. Add a compact `/risk/rate-utilization` safety-lane display for submit/modify qsize and limiter state, including safety backlog threshold metadata if currently published.
2. Add tests first for the exact API/UI contract.
3. Keep the phase manager-only unless missing telemetry requires runner changes.
4. Verify with focused pytest, `npm run build`, Playwright screenshots, manager rebuild/recreate, and `/api/v1/healthz`.

## Deployable Follow-Up Phase - 2026-08-09

**Phase completed:** Manager-only RiskEngine rate-utilization Health-page surface. This phase did not change NT-core, strategy YAML, SDK submitters, or strategy containers.

**Scope shipped:**

- Extended `/api/v1/risk/rate-utilization` to keep the legacy keyed `strategies` object and add a flat `utilization` array for frontend consumption.
- Enriched rate-utilization rows with published safety-lane metadata from `metadata`: `config_risk_max_order_submit_safety_rate` and `config_risk_safety_backlog_*`.
- Fixed the frontend data layer to consume both object-shaped and array-shaped `strategies` responses instead of silently dropping object-shaped endpoint results.
- Added a compact Health-page table for submit queue, modify queue, limiter state, safety backlog thresholds, and safety-lane rate.
- Rebuilt `nui/manager/static/v3/dist/v3_app.js`.

**Verification evidence:**

- Red test before patch: `pytest -q tests/test_risk_rate_utilization_contract.py` returned `3 failed`, covering missing safety backlog metadata, missing frontend object handling, and missing Health-page display.
- Focused green suite after patch: `pytest -q tests/test_risk_rate_utilization_contract.py tests/test_i4_h1_order_events_tags.py tests/test_frontend_build.py tests/test_a3_t1_7_chunks_2_5_router_carves.py::test_risk_router_owns_all_five tests/test_a3_t1_7_chunks_2_5_router_carves.py::test_manager_includes_risk_router` returned `36 passed, 1 skipped`.
- Frontend build: `npm run build` in `nui/manager/static/v3` compiled 2 files successfully.
- Known unrelated test gap: full `tests/test_a3_t1_7_chunks_2_5_router_carves.py` still fails `test_manager_loc_below_canonical_target` because `manager.py` is 971 LoC versus the historical 800 LoC gate; this patch did not touch `manager.py`.
- Deployment: `docker compose build manager && docker compose up -d --no-deps --force-recreate manager`.
- Deployed image: `nt-v3-manager:latest sha256:c15f5a45770ada51903da2fd6f78983ebb5f8f3db0ad7c184f9c50fb6af311f2`.
- Deployed health: `curl -fsS http://127.0.0.1:8096/api/v1/healthz` returned `{"ok":true,"pg_poll_age_s":1.2}` after recreate.
- Authenticated `/api/v1/risk/rate-utilization` returned both `strategies` and `utilization`, with `max_order_submit_safety_rate: "50/00:00:01"` and backlog thresholds `50 / 100 / 250` for active strategies. Submit/modify buckets were empty in the live API response because current live telemetry had safety metadata but no fresh `submit_rate_*` / `modify_rate_*` `portfolio_stats` rows at verification time.
- UI verification screenshots: `/home/neelesh/NT-V3/tmp/screenshots/RiskEnginePhase/rate_utilization_health_page/001_error_missing_screenshot_dir.png` through `/home/neelesh/NT-V3/tmp/screenshots/RiskEnginePhase/rate_utilization_health_page/005_fullpage_health_rate_utilization.png`; snapshot evidence in `/home/neelesh/NT-V3/tmp/screenshots/RiskEnginePhase/rate_utilization_health_page/006_health_snapshot.md`.
- UI verification note: the Health page rendered `Risk engine · rate utilization` with rows showing strategy, limiter, submit queue, modify queue, safety backlog, and safety lane. Browser console had one pre-existing/auth-flow 401 for `/api/v1/strategies` during auto-login; the authenticated page and API rendered successfully.

**Next session pickup:**

If live submit/modify queue values are still empty, investigate why NUIBridgeActor is not publishing fresh `submit_rate_*` / `modify_rate_*` rows to `portfolio_stats`. Keep that investigation strategy-side/runtime-only unless the manager reader contract is proven wrong.

## Runtime Telemetry Follow-Up Phase - 2026-08-09

**Phase completed:** Strategy-side RiskEngine rate-stat publisher fix and S8 canary. This phase did not change NT-core, risk YAML, SDK submitters, manager code, or non-canary strategy containers.

**Root cause fixed:**

- `strategies.shared.circuit_breaker.get_rate_stats()` converted NT rate intervals with `float(interval)`, but NT returns `datetime.timedelta` from `RiskEngine.max_order_submit_rate()` and `max_order_modify_rate()`. That raised, was caught at debug level, returned `{}`, and prevented `NUIBridgeActor._publish_rate_stats()` from writing `submit_rate_*` / `modify_rate_*` rows.
- `NUIBridgeActor` only published rate stats on the portfolio-stats timer, default 15 minutes, so even a fixed publisher could leave the Health page empty after restart until the first timer tick.

**Scope shipped in `/home/neelesh/Nautilus_Strategies`:**

- Added `_interval_seconds()` to normalize NT `timedelta` intervals and numeric intervals before publishing rate utilization.
- Added an immediate `self._publish_rate_stats()` seed in `NUIBridgeActor.on_start()` after the periodic `nui_bridge_calc_stats` timer is registered.
- Added focused tests:
  - `tests/test_circuit_breaker_rate_stats.py`
  - `tests/test_nui_bridge_rate_stats_startup.py`

**Verification evidence:**

- Red test before patch: `pytest -q tests/test_circuit_breaker_rate_stats.py` returned `1 failed` because `get_rate_stats()` returned `{}` instead of a `submit` bucket.
- Red startup guard before patch: `pytest -q tests/test_nui_bridge_rate_stats_startup.py` returned `1 failed` because `on_start()` did not seed rate stats.
- Focused green suite after patch: `pytest -q tests/test_circuit_breaker_rate_stats.py tests/test_nui_bridge_rate_stats_startup.py tests/test_f001_portfolio_stats_writer_upsert.py tests/test_tp205_timestamptz_writers.py` returned `5 passed, 1 skipped`.
- Deployment/canary: restarted only `nt-v3-s8-elliotv5ho-5m`; source is bind-mounted from `/home/neelesh/Nautilus_Strategies/strategies` into `/app/strategies`, so no runner image rebuild was required.
- Canary health: `nt-v3-s8-elliotv5ho-5m` returned to `Up ... (healthy)`.
- Canary logs: RiskEngine bound, NUIBridge PG connected, `NUIBridgeActor started`, and `TradingNode: RUNNING`; no `Traceback`, `ERROR`, `rate stats publish failed`, or circuit-breaker binding failure appeared in the post-restart log window.
- PostgreSQL proof for `s8_elliotv5ho_5m_binance_nt`: all 12 rate-stat rows appeared immediately after startup: `submit_rate_limit`, `submit_rate_interval_secs`, `submit_rate_recv_count`, `submit_rate_sent_count`, `submit_rate_qsize`, `submit_rate_is_limiting`, and the matching `modify_rate_*` rows. Observed values included submit/modify limits `30`, interval seconds `1`, queue sizes `0`, and limiter flags `0`.
- Direct unauthenticated API probe to `/api/v1/risk/rate-utilization` correctly returned `401 Missing token`; manager endpoint verification should be done with an authenticated browser/API session if a screenshot refresh is needed.

**Next session pickup:**

Roll this strategy-side bind-mounted telemetry fix through the remaining active strategy containers with the same one-at-a-time restart discipline, then refresh the authenticated Health page screenshot to confirm submit/modify columns no longer show empty values fleet-wide.

## Adversarial Audit Round 1 - Design And Safety

**Audit question:** Can this plan accidentally let entries bypass rate limits or make live risk worse while trying to protect exits?

Findings and fixes folded into the plan:

- **A1 Mixed-list bypass:** Current code routes an entire `SubmitOrderList` to the safety lane when any leg has `"safety"`, and the current unit test asserts that behavior. Fixed by Step 3 requiring all-safety classification first, with list splitting only if order-list semantics are proven safe.
- **A2 Unbounded backlog:** Current code logs qsize above 100 but does not bound or escalate. Fixed by Step 4 requiring warning, critical, maximum, and operator-control behavior.
- **A3 Venue-rate mismatch:** A local buffer can still drain too quickly for Binance account/IP limits. Fixed by Steps 2, 4, 8, and 9 requiring explicit safety rate, aggregate monitoring, canary, and stop conditions.
- **A4 HALTED bypass risk:** Safety cannot mean "always submit." Fixed by Step 3 and Step 10 preserving and proving `HALTED` denials.
- **A5 Reduce-only fallback risk:** Enabling `throttle_exempt_reduce_only` broadly can misclassify untagged orders. Fixed by Step 2 setting it false in live and Step 5 requiring explicit tags.
- **A6 Constructor compatibility:** The safety keys are compatible with live construction because `LiveRiskEngineConfig` inherits `RiskEngineConfig`, and `run.py` passes the dict into `LiveRiskEngineConfig(**risk_engine_values)`. Fixed by Step 7 adding an image import smoke check so source compatibility is proven inside the built runner.

Residual risk after fixes: the final maximum-backlog behavior needs an operator decision because "never drop" and "bounded memory" conflict. The plan blocks live rollout until that behavior is chosen and tested.

## Adversarial Audit Round 2 - Operational And Documentation

**Audit question:** Can this plan pass tests but still fail in deployment, observability, or operator understanding?

Findings and fixes folded into the plan:

- **B1 Stale design doc:** Operators may read the old Phase I doc and miss current implementation truth. Fixed by Step 1 and Step 10 linking the old doc to this plan and final evidence.
- **B2 Defaults hide demo behavior:** Core defaults make the safety lane active even when YAML omits keys, and the current compose overlays pass `--demo`, bypassing the non-demo live required-key gate. Fixed by Step 2 requiring explicit YAML plus mode-sensitive runner-contract tests.
- **B3 Full risk envelope omitted:** The earlier plan only added safety keys, but `run.py`'s existing real-capital contract also requires `max_order_modify_rate` and non-empty `max_notional_per_order`. Fixed by Step 2 requiring the full risk-envelope keys.
- **B4 Bind mount vs compiled core confusion:** SDK/config edits restart quickly, but core edits need image rebuild. Fixed by Step 7 requiring image build evidence from captured SHA and an image-level config smoke check.
- **B5 Observability can lie:** STOP order type and reduce-only are not canonical safety signals; additionally `/risk/rejections` does not currently select `tags`. Fixed by Step 6 requiring tag-backed report/API tests and either patching or de-scoping that endpoint.
- **B6 Canary can be too weak:** A simple healthy boot does not prove saturated throttle behavior, and a demo canary does not prove real-capital exchange behavior. Fixed by Step 8 requiring controlled burst evidence and explicit canary mode labeling.
- **B7 Rollback gap:** Rolling back image without querying safety denials can hide partial failure. Fixed by Step 10 requiring rollback queries.

Residual risk after fixes: live proof still depends on a safe way to generate a saturated standard submit window. If that cannot be done live, it must be done in a runtime-equivalent sandbox before fleet rollout, and the live rollout must rely on canary observation plus conservative exposure.

## Required Verification Before Completion

Do not mark this work complete until these artifacts exist:

- Updated original doc status note.
- Forensics directory with SHAs, config inventory, build logs, test logs, canary logs, and final live/sandbox proof.
- Passing focused tests for core safety lane, strategy safety discriminator, and order event tags.
- Explicit full risk-envelope config in every active strategy or a documented exemption.
- Operator runbook update with rollback and log queries.

## Next Session Pickup

The original core integration checklist is complete. For future work, continue from the 2026-08-07 follow-up section above and choose one manager-only or runner-only phase with explicit verification and deployment evidence.

```bash
cd /home/neelesh/NT-V3 && codex 'Resume risk-engine development from docs/superpowers/plans/2026-08-04-risk-engine-core-integration.md. Start at the 2026-08-07 follow-up phase note, pick one deployable phase, use TDD and verification-before-completion, update this document with evidence, and deploy only the services touched by the phase.'
```
