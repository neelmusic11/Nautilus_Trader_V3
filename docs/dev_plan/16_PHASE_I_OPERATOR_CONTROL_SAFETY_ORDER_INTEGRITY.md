# Phase I — Operator Control & Safety-Order Integrity

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md` §Dashboard + memory `project_pending_items_priority_2026_06_15.md`. Governed by `CLAUDE.md` §1 (2×2 review + human checkpoint), §5 (ten anti-drift rules), §6 (living operating state).

- **Status:** DEFINED — opened 2026-06-23 from a live incident investigation (S8 GRASS exit "error" + SAHARA "skip invalid"). Item I-1 IN PROGRESS (pre-fix audit).
- **Milestone:** post-B+ safety track; runs in parallel with Phase G (shares the order-submit / `-1003` rate surface) and is coupled to the live fleet (LD-RD-1 partial-lifted — S4/S5/S6/S8/S11/ns4dca trading).
- **Depends on:** Phase 15 universal command lifecycle (DEPLOYED — the working force_exit path) + the bridge connection thread-safety fix (Part A, NS #58).
- **Blocks:** nothing structurally; but I-1 (naked positions) and I-2 (broken flatten) are live SAFETY gaps — treat as expedited.

**Status update (2026-08-04):** this document is now a historical design record. Current-source analysis and the concrete remaining integration/audit plan live in `docs/superpowers/plans/2026-08-04-risk-engine-core-integration.md`.

**Final I-1b integration status (2026-08-04):** NT-V3 risk-engine safety lane was implemented, rebuilt into `nt-v3-nautilus-runner:risk-i1b-7305c77-dirty-dd10823307a1`, canaried on `nt-v3-ns4dca-ctl`, and rolled across the active demo strategy fleet. Evidence is under `docs/sys_docs/_forensics/2026-08-04/risk-engine-core-integration/`. Saturated-throttle proof was performed in image-level tests and a controlled in-container synthetic canary burst; no deliberate real-exchange order flood was performed.

---

## Why this phase exists

A 2026-06-23 investigation of two operator-reported failures (S8 GRASS "Exit shows error", SAHARA "skip shows invalid", "recon looks broken") found that the *reported* symptoms were mostly UX confusion over a close that actually succeeded — but underneath sat **two genuine, persistent live-safety defects plus three UX/observability defects** that prior audits never closed. They persist because each was either on a code path the Phase-15 audits didn't cover, or was explicitly deferred:

1. The order-submit rate-limiter **silently DENIES protective stop-loss orders and exit orders** → positions left naked on the venue (verified: SAHARA open 06-22 05:05 with its `hard_floor` stop dropped by `MAX_ORDER_SUBMIT_RATE`, never retried).
2. The kill-switch / Halt+Flat **fleet-wide flatten fails** ("no handler registered" on every strategy, verified 2026-06-21 13:27:30) — a command-verb-casing routing fragility; the fix exists in-repo but is **not live-re-proven**.
3. A successful force_exit shows the operator an **error/false-failure** (fire-and-forget promise, no completion signal).
4. The **Failed-entries panel mixes denied protective STOPS with denied entries** — burying the single most important safety signal under a Retry/Skip UI that makes no sense for a stop.
5. CSRF cookie expires at 15 min and the refresh only triggers on 401, so every state-changing operator action (force_exit, dismiss, reduce, locks) **bare-403s "Invalid CSRF token"** on a stale session.

Forensic source: `docs/sys_docs/_forensics/2026-06-23/` (this investigation) + the live evidence cited per item below.

---

## Work items (priority order)

> Severity legend: 🔴 live-safety CRITICAL · 🟠 operator-trust HIGH · 🟡 MEDIUM.
> Each item runs the §7 8-step loop wrapping the §1 2×2 (R1/R2 code-review + delegated adversarial audit, human checkpoint before applying fixes). DoD = a named runtime-evidence artifact, never a merge.

### 🔴 I-1 — Protective & exit orders must never be throttle-dropped

**Problem.** NT-core RiskEngine builds `ORDER_SUBMIT_THROTTLER` in **drop mode** (`output_drop=_deny_new_order`, `nautilus_core/nautilus_trader/risk/engine.pyx:143-153`). Every submit funnels through it (`engine.pyx:1163-1164`) with **no `reduce_only` / safety-tag exemption** — only the all-or-nothing `bypass` flag escapes it (`engine.pyx:416-418, 427-435`). S8 (and S3/S4/S5) are configured at `max_order_submit_rate: "5/00:00:01"` (`Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/strategy_config.yaml:31`). When S8 opens positions in a burst, the 6th+ order in any 1s window is dropped → `OrderDenied(reason='Exceeded MAX_ORDER_SUBMIT_RATE')`. The dropped orders include the `hard_floor` protective stop (`Nautilus_Strategies/strategies/shared/hard_floor_stop.py:151-169`) and `MARKET_EXIT` / force_exit closes (`nui/sdk/client.py:2402-2428, 2531, 2658`). There is no automatic retry — the safety order is simply gone.

**Deploy reality.** NT-core is COMPILED into `nt-v3-nautilus-runner` (`runner/Dockerfile:51-59`), **not** bind-mounted. NT-core changes need a runner-image rebuild + fleet restart. `nui/sdk` and `strategies/` ARE bind-mounted (config + SDK + strategy changes need only a strategy restart).

**Approach (layered — backstop fast, structural fix durable):**
- **I-1a (backstop, bind-mounted, no rebuild) — retry-on-deny for protective/exit safety orders.** Add an `on_order_denied` path that detects `reason == "Exceeded MAX_ORDER_SUBMIT_RATE"` on a `reduce_only`/`hard_floor`/`MARKET_EXIT` order and re-submits after the throttle window clears, with a bounded retry count and a guard against re-submitting onto an already-closed position. Touch points: `strategies/shared/hard_floor_stop.py` submit site + a shared order-denied handler in `strategies/shared/` (note `lifecycle_preflight.py` already references `on_order_denied`).
- **I-1b (durable structural fix, NT-core + rebuild) — safety orders structurally cannot be dropped.** In `risk/engine.pyx`, branch at the submit boundary so `reduce_only` (and/or `hard_floor`/`MARKET_EXIT`-tagged) orders either (i) bypass the dropping throttler and go straight to execution, or (ii) route to a **second, buffering** throttler (the Rust throttler already supports buffer-mode = delay-never-drop, `crates/common/src/throttler.rs:256-264`). Expose it as a new `RiskEngineConfig` knob (e.g. `throttle_exempt_reduce_only: bool`, `risk/config.py:41-45`) so it is per-strategy and audit-visible, keeping `bypass:false` intact (our `run.py:373-374` forbids `bypass:true`).
- **I-1c (optional immediate operator relief, config-only) — raise `max_order_submit_rate`** on the live strategy configs to a value comfortably above worst-case burst, as a stop-gap until I-1b ships. Blunt (raises ceiling for entries too; must stay under Binance's own `-1003` IP limit). Operator decision at the human checkpoint.

**DoD.** Live evidence (`_forensics/2026-06-23/I-1/`): a strategy opens a position in a burst dense enough to have previously dropped its stop, and the protective `hard_floor` stop is confirmed ACCEPTED on the venue (no `MAX_ORDER_SUBMIT_RATE` denial, or a denial followed by a successful retry). Plus a behavioural test that a reduce_only safety order survives a saturated throttle window.

**Kill criterion.** If a safety-order exemption cannot be made without either (a) breaching Binance's `-1003` IP rate limit, or (b) introducing an unbounded retry loop, STOP and escalate — do not ship a fix that trades a naked-position risk for a `-1003` fleet ban.

---

### 🔴 I-2 — Kill-switch / Halt+Flat flatten correctness + live re-prove

**Problem (root-caused).** `nui_commands` has **two case-sensitive claimers**: the NS bridge claims `command IN ('kill_switch','force_exit')` lease-free (`Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:4934-4951`) and republishes msgbus `commands.exec.<sid>` (`:5002`) to the installed lifecycle handler (`command_lifecycle.py:295`, installed via `nui_pg_wiring.py:478`); the SDK legacy daemon claims `command NOT IN ('recon_adopt','force_exit')` (`nui/sdk/client.py:1322-1329`) and rejects force_exit with "no handler registered" (`client.py:3058-3064`). The partition is correct **only if the verb is exactly lowercase `force_exit`**. At the 2026-06-21 13:27:30 incident the *deployed* relay daemon wrote an **un-normalized `FORCE_EXIT`** row → bridge's lowercase-only claim skipped it, SDK's lowercase-only exclusion failed to skip it → SDK consumed + rejected it on every strategy. The dashboard per-position Exit works because manager `enqueue_command` ALWAYS normalizes (`nui/manager/commands.py:118-125, 208`).

**Current state.** The normalize-in-both-producers fix + `ensure_reducible` REDUCING transition (M-CL5) **is in-repo** and baked into the post-incident relay image (built 2026-06-21 20:48). Manager halt_flat (`nui/manager/routers/strategies_2.py:192-269`) is consistent with the dashboard path. **But the flatten path has NOT been live-re-proven since the fix** — and a single future un-normalized producer would silently re-open the exact failure.

**Approach.**
- **I-2a — defense-in-depth: make both claim filters case-insensitive.** `lower(command) IN ('kill_switch','force_exit')` (bridge, `nui_bridge_actor.py:4948`) and `lower(command) NOT IN ('recon_adopt','force_exit')` (SDK, `client.py:1327`). Removes the dependency on every producer normalizing perfectly, forever.
- **I-2b — CI drift gate** between `ops/telegram-relay/command_norm.py` and `nui/manager/commands.py::_CANONICAL_ALIASES` (keep/strengthen `tests/test_command_norm_vendor_sync.py`); add a test asserting an un-normalized verb still routes to the bridge (proves I-2a).
- **I-2c — deploy + live re-prove (operator-gated).** Rebuild/confirm relay image; `fleet-restart.sh --recreate --gap 30 --rate-aware`; then trigger BOTH the manager Halt+Flat endpoint AND an autonomous daemon fan-out against an open position and confirm `[NUIBridge] force_exit claimed … publishing commands.exec.<sid>` + tagged reduce-only close + PositionClosed on **every** strategy.

**DoD.** Live evidence (`_forensics/2026-06-23/I-2/`): a Halt+Flat AND an autonomous kill-switch fan-out each producing a confirmed close on every strategy holding a position (the same evidence chain the dashboard Exit produced for `cmd:48`), with zero "no handler registered" rows in `nui_audit_log`.

**Kill criterion.** If a live re-prove still shows any strategy failing to flatten, STOP — the routing model is structurally wrong, not just a casing bug; escalate to redesign the single-consumer claim.

---

### 🟠 I-3 — Honest force_exit outcome in the UI

**Problem.** The Exit dispatch is fire-and-forget: `doConfirm` discards the promise (`v3_app.jsx:2719`), `NTBus.forceExit` has no `.catch` (`nt_data.js:1106-1119`), the only error toast is the synchronous-only catch (`v3_app.jsx:2608`), and there is **no real completion signal** — the `force_exit_ack` SSE listener (`nt_data.js:2448`) has **no publisher anywhere** (only `kill_switch_ack` is emitted, `strategies_2.py:289`). So a successful async close shows nothing positive, and a 404-after-close / 403 surfaces (if at all) as "looks like it failed."

**Approach.** (a) Add `.catch` + outcome classification to `NTBus.forceExit`: 200/202 "queued" → success info; 404 "could not be found" after a close → neutral "Position already closed", not an error. (b) Stop fire-and-forget — `doConfirm` awaits/`.catch`es so all outcomes route to one correctly-toned toast. (c) Implement the missing completion publisher: emit `FORCE_EXIT_ACK` on `lifecycle:completed` so the already-wired listener fires a genuine success toast. Rebuild `dist/`.

**DoD.** Manual UI evidence (screenshots, per the Playwright verification protocol): clicking Exit on a real open leg shows "queued" then a true "closed" confirmation, and clicking Exit on an already-closing position shows a neutral message — never a red error on a successful close.

**Kill criterion.** If a reliable completion signal can't be wired without coupling the UI to projection internals, ship (a)+(b) (honest classification) and defer (c).

---

### 🟠 I-4 — Failed-entries panel must not bury safety-order denials

**Problem.** `get_failed_entries` (`nui/manager/routers/reports.py:302-364`) selects all `event_type IN ('REJECTED','DENIED','CANCEL_REJECTED','MODIFY_REJECTED')` with **no `order_type` filter** — a denied `STOP_MARKET` (hard_floor) or `MARKET_EXIT` appears identical to a denied entry, under a "Failed entries" header with Retry/Modify/Skip actions (`v3_app.jsx:597-707`) that are meaningless for a safety order. `order_type`/`event_type` are already selected server-side (`reports.py:322-323, 361-362`) but `order_type` is dropped in the frontend ingest (`nt_data.js:1469-1502`).

**Approach.** Thread `order_type` through `nt_data.js`; in the panel, split denied **safety orders** (stop / MARKET_EXIT / reduce_only) into a distinct, louder "⚠ Safety order denied" section without Retry/Modify, ideally linking the operator to re-arm/close. This is the observability complement to I-1 — a denied stop should ALERT, not sit mislabelled.

**DoD.** UI evidence: a denied protective stop renders in its own safety-alert section (not "Failed entries"), with no nonsensical Retry/Modify actions; a behavioural/test fixture proves the classification by `order_type`.

**Kill criterion.** none (cosmetic-tier risk); may be deferred behind I-1/I-2 if time-constrained.

---

### 🟡 I-5 — CSRF session-expiry auto-heal (shared root cause)

**Problem.** The `nautilus_csrf` cookie is minted with `max_age = _ACCESS_TOKEN_TTL = 900s` (15 min) at login/refresh (`routers/auth.py:116-124, 172-180`; `auth.py:124`), but `apiFetch`'s transparent refresh fires **only on 401** (`nt_data.js:385-410`). A CSRF failure is **403** (`auth.py:188-190`), so after 15 min idle every CSRF-gated write (force_exit `trades.py:171`, dismiss `reports.py:371`, reduce, locks) bare-403s "Invalid CSRF token" and the raw string reaches the operator (`v3_app.jsx:2572`). This is the literal cause of the SAHARA "skip → invalid".

**Approach.** Treat a 403-with-CSRF-detail like a 401 in `apiFetch`: trigger `_refreshTokenOnce()` (which re-mints the cookie, `routers/auth.py:172-180`) then replay once. Optionally decouple the CSRF cookie lifetime from the 15-min access TTL (it's a double-submit token, not a credential). Map any residual CSRF 403 to a friendly "Session refreshed — please retry" toast.

**DoD.** UI evidence: a state-changing action on a >15-min-idle session succeeds transparently (or shows a friendly retry), never a bare "Invalid CSRF token".

**Kill criterion.** none.

---

### ⟶ I-6 — (reference only) position-id namespace commingling

Not new work in Phase I. The SAHARA recon flip-flop (positions bouncing between `S8-ELLIOT-SAHARAUSDT-PERP-1-LONG` and the venue-namespace `SAHARAUSDT-PERP.BINANCE-LONG`, producing `cache_says_closed` NULL-pnl phantom rows) is the **deferred Part B / Phase E.5 universal commingling** work (S8 still runs under the shared NT id `ElliotV5HO_NT-000`). Tracked there; cross-linked here because it is the recon-adjacent root the operator perceived as "recon broken." Do NOT duplicate the fix in Phase I.

---

## Sequencing & deploy

1. **I-1** first (naked positions = highest realized risk). I-1a (backstop, bind-mount, no rebuild) can land + restart fast; I-1b (NT-core) batches a runner rebuild. Offer I-1c relief at the I-1 human checkpoint.
2. **I-2** next (the safety net itself). I-2a/I-2b are code; I-2c is the operator-gated deploy + live re-prove.
3. **I-3 / I-4 / I-5** (operator-trust UX). I-5 is the shared CSRF root and cheaply fixes a class of failures; I-3/I-4 are dashboard `dist/` rebuilds.
4. Batch the runner rebuild (I-1b) and the fleet restart with I-2c so there is ONE operator-gated `fleet-restart.sh --recreate --gap 30 --rate-aware`, and ONE manager-image/`dist` rebuild for I-3/I-4/I-5.

**Branches (off origin/main, worktrees per discipline):** NT-V3 and NS work each on a fresh `phase-i-<item>` branch; live checkouts are `b007-s8-elliot-5m-parity` (NT-V3) / `phase-15-command-lifecycle` (NS) and must be reconciled to main before deploy. Cross-repo changes (I-1, I-2) are atomic per §10. Forensic capture before any destructive runtime change per §9.

---

## To-do checklist

- [ ] **I-1a** retry-on-deny backstop for reduce_only/hard_floor/MARKET_EXIT safety orders (NS, bind-mount) — 8-step loop + 2×2 + human checkpoint
- [x] **I-1b** NT-core safety-order throttle exemption / buffering lane + `RiskEngineConfig` knob (NT-core, rebuild) — 2×2
- [ ] **I-1c** (operator decision) immediate `max_order_submit_rate` relief on live configs
- [x] **I-1** runtime re-prove: safety-tagged order survives a saturated standard submit throttle in image/synthetic proof; fleet demo rollout health and observed safety-tagged lifecycle recorded → `_forensics/2026-08-04/risk-engine-core-integration/`
- [ ] **I-2a** case-insensitive claim filters in bridge + SDK (NS + NT-V3, atomic)
- [ ] **I-2b** command-norm CI drift gate + un-normalized-verb routing test
- [ ] **I-2c** deploy relay/runner + fleet restart + live re-prove Halt+Flat AND autonomous fan-out → `_forensics/2026-06-23/I-2/`
- [ ] **I-3** force_exit `.catch` + outcome classification + `FORCE_EXIT_ACK` completion publisher; rebuild `dist/`
- [ ] **I-4** thread `order_type`; split safety-order denials into their own alert section
- [ ] **I-5** apiFetch 403-CSRF → refresh+replay; friendly message; optional CSRF cookie TTL decouple
- [ ] update `00_INDEX.md` §Dashboard rows + memory tracker on each item close (rule 2)

## 2026-06-23 — I-1 pre-fix adversarial audit dispositions (human checkpoint cleared)

Delegated adversarial pre-fix audit (agent `a46eb87d…`) found 5 CRITICAL design flaws BEFORE any code — the design's discriminator did not match live code. Dispositions (operator-confirmed at the §1 checkpoint):

| ID | Sev | Finding | Disposition |
|---|---|---|---|
| C-1 | 🔴 | `reduce_only` does NOT tag spot hard_floor stops (`hard_floor_stop.py:129-149`) | **Redesign** — key on a new `tags=["safety"]`, never on `reduce_only` |
| C-2 | 🔴 | `MARKET_EXIT` tag does not exist in submit code (closes are `cmd:<id>`/untagged) | **Redesign** — add `safety` tag to hard_floor (both branches) + all SDK closes (`client.py:2402-2428,2531,2658`) |
| C-3 | 🔴 | I-1a reactive ~1s retry leaves a guaranteed no-stop window | I-1a = backstop ONLY, never terminal; I-1b makes the drop impossible |
| C-4 | 🔴 | I-1a collides with existing `fill_handlers.handle_rejection`/`_binance_error_classifier` (P7-L) → double-submit / false entry-cleanup on a denied stop | Integrate into existing path w/ entry-vs-safety discrimination |
| C-5 | 🔴 | rate-limit deny is tier-0 unrecognized today; mis-routing to `REDUCE_ONLY_REJECTED` could "conclude already-flat" → abandon a naked position | New distinct classifier `event_type` for rate-limit drop |
| H-6/7 | 🟠 | Cython buffering throttler is UNBOUNDED; needs `.pxd` edit + recompile + unique timer name | Bounded buffer + qsize-aging alert; dedicated throttler field |
| H-8 | 🟠 | I-1b option (i) **bypass** re-creates the `-1003` fleet-ban risk | **Reject bypass** → option (ii) dedicated never-drop *rate-limited* lane |
| H-9 | 🟠 | reduce_only "would not reduce" deny (`engine.pyx:427-435`) is permanent → naive retry loops forever | Terminal → cancel-not-rearm |
| H-11 | 🟠 | OrderDenied may arrive on the Tokio thread; Cython Throttler not thread-safe | Verify delivery thread; marshal re-submit onto event loop |
| M-10/12/13, L-14 | 🟡 | config-key boot crash; stale-COID orphan stop; Phase-15 double-retry; Binance order ceiling ≈300/10s (per-account) | per-item handling in impl spec |

## REVISED I-1 design (supersedes the first-cut approach above)

1. **I-1c (✅ DEPLOYED + VERIFIED 2026-06-23):** `max_order_submit_rate` `5→30/00:00:01` on the 6 live configs (S3/S4/S5/S6/S8/S11). Deployed via `fleet-restart.sh --rate-aware` (all 6 healthy); every strategy booted `Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01`. Evidence: `docs/sys_docs/_forensics/2026-06-23/I-1c-deploy/AFTER_deploy_verified.md`. Watch-item: per-strategy×6 aggregate vs ~300/10s account order ceiling — a single runaway at 30/s approaches it; structurally capped by I-1b's rate-limited buffering lane (NOT bypass).
2. **Discriminator (do BEFORE I-1a/I-1b code, closes C-1/C-2/C-5):** add `tags=["safety"]` to BOTH hard_floor branches (futures + spot) and to EVERY SDK close submit; add a distinct rate-limit-drop classifier `event_type`. All exemption/retry keys on the tag, never on `reduce_only`.
3. **I-1b = the durable owner — NT-core option (ii) buffering never-drop lane:** route `safety`-tagged orders to a SECOND, dedicated, bounded, never-drop throttler (own unique timer name; qsize-aging alert) that STILL rate-limits (no `-1003`). New default-off `RiskEngineConfig` knob `throttle_exempt_reduce_only` added to `run.py` `_ALLOWED_RISK_ENGINE_KEYS` + startup-audit-logged; keeps `bypass:false`. Plus the structural extra the audit surfaced: **sequence the protective stop out of the entry burst** so it rarely collides.
4. **I-1a = narrow bind-mounted backstop only:** integrate into the existing `handle_rejection`/classifier path; retry ONLY strategy-autonomous `safety`-tagged orders on the rate-limit `event_type`; bounded counter; new COID + hard_floor tracking-dict update; cache check position-still-open ("would increase position" = terminal → cancel); re-submit marshalled onto the event loop; explicitly EXCLUDE Phase-15 force_exit closes. Removed/neutered once I-1b is live (§5 rule 4, delete-in-same-PR).

## Locked decisions

- **LD-I-1 (2026-06-23):** named "Phase I" (not H) because `12_PHASE_H_*` already holds the portfolio_stats cold-archive phase; no renumber of existing phases.
- **LD-I-2 (2026-06-23):** I-1c relief = `30/00:00:01` on all 6 live configs (operator-approved). Applied to working tree; deploy (restart) operator-gated.
- **LD-I-3 (2026-06-23):** I-1b = buffering never-drop lane (option ii). Bypass (option i) REJECTED — violates the `-1003` kill criterion.
- **LD-I-4 (2026-06-23):** safety orders are identified by an explicit `tags=["safety"]`, NEVER by `reduce_only` (venue-conditional) — applies fleet-wide to hard_floor stops AND all SDK closes.
