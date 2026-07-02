# Phase G0 — Margin Safety: FINALIZED CORE-NATIVE UNIVERSAL DESIGN

**Status:** IMPLEMENTED (flag defaults OFF → no live behaviour change). Deploy = nautilus_core recompile → operator-gated fleet restart + per-node enablement after H3 sign-off. See §8 IMPLEMENTATION STATUS.
**Source-verified 2026-07-02** against `/home/neelesh/NT-V3/nautilus_core` + `/home/neelesh/Nautilus_Strategies`.

**LOCKED (operator):** ISOLATED margin for ALL futures strategies, fleet-wide.
**MANDATE (operator):** solution must be **core-engine-native** (in `nautilus_core`'s Binance adapter) and **universal** (every NT-V3 futures strategy via the adapter — no per-strategy code, no out-of-band NS REST). Aligns with [[project-nt-core-native-mandate]].

---

## 1. Problem (verified live risk today, independent of co-hosting)
- Live futures strategies share ONE Binance USDⓈ-M account. Margin mode is **per-symbol**, defaults to **CROSS**; **S4/S5/S8 set nothing → CROSS** → shared liquidation pool → one strategy's drawdown can liquidate a sibling.
- The only ISOLATED-setting today is **out-of-band NS** (`futures_risk.set_symbol_leverage`, used bespoke by S6/S1) — NOT core-native, NOT universal, and the account-margin gate `margin_ratio_ok` is **dead code**.

## 2. NT-core capabilities cross-reference (what the engine already gives us)
| Capability | Location | Notes |
|---|---|---|
| Config carrier | `BinanceExecClientConfig.futures_margin_types: dict[BinanceSymbol, BinanceFuturesMarginType]` | config.py:220; run.py:1462/1496 already plumbs it. Static per-symbol dict. |
| Enum | `BinanceFuturesMarginType` (ISOLATED / CROSSED) | futures/enums.py |
| Apply at connect | `BinanceFuturesExecutionClient._update_account_state()` | futures/execution.py:217-228 — POSTs `set_margin_type` per configured symbol in a `TaskGroup`. **CONNECT-ONLY** (R1-verified: no periodic emitter / no set_timer in the adapter — my earlier "periodically" claim was WRONG). ⇒ the submit-path hook is the SOLE dynamic-universe coverage. |
| Per-symbol current state | `query_futures_symbol_config()` → `BinanceFuturesSymbolConfig.marginType` | account.py:257 — the engine ALREADY reads each symbol's CURRENT margin mode at connect (futures/execution.py:233); today only used for leverage, not margin. |
| HTTP setter | `BinanceFuturesHttpAccount.set_margin_type(symbol, type_)` | http/account.py:969 → `POST /fapi/v1/marginType`. |
| Order submit hook point | `BinanceExecutionClient._submit_order()` → `_submit_order_inner()` | execution.py:800/807. Futures does NOT override → clean place for a futures-side override. |

**Binance constraint:** `/fapi/v1/marginType` returns **-4048** if the symbol has an open position OR open order; **-4046** if already the requested type. So a symbol can only be switched while **flat with no resting orders** (note: a resting `hard_floor` stop is an open order → blocks the switch).

**Gap in the existing native path:** `_update_account_state` (a) is a STATIC dict (no dynamic universe), and (b) runs `set_margin_type` in a `TaskGroup` whose results are unguarded → a single -4048 raises an ExceptionGroup that can **abort account-state update / connect** (frozen-fleet failure class).

## 3. FINALIZED SOLUTION — core-native, universal (all in `nautilus_core` Binance futures adapter)

### G0-A · Account-wide default margin type (the structural fix)
1. **New config field:** `BinanceExecClientConfig.futures_default_margin_type: BinanceFuturesMarginType | None = None` (complements the existing per-symbol `futures_margin_types`; per-symbol overrides the default). NS `run.py` sets it to `ISOLATED` for every futures node from a fleet config default.
2. **Enforce at connect + periodic refresh** — in `_update_account_state`, after `query_futures_symbol_config()` (which returns each symbol's current `marginType`), for every symbol whose current `marginType != desired` **and which is flat** (no open position in the account snapshot / no open order), call `set_margin_type(symbol, desired)`. **Per-symbol guarded** (`try/except BinanceError`): swallow **-4046** (already set) and **-4048** (has position/order → cannot change, log once + skip); NEVER let one symbol's failure abort the loop (replace the unguarded `TaskGroup` with per-symbol guarded awaits, or gather with `return_exceptions=True` + per-result handling). Cache result in `self._symbol_margin_types: dict[str,str]`.
3. **Close the dynamic-universe gap — futures `_submit_order` override (lightweight, cached, NON-blocking):** override `_submit_order` in `BinanceFuturesExecutionClient`:
   - Fast path: if `futures_default_margin_type` is None, or the symbol is already cached as desired → `await super()._submit_order(command)` immediately (zero added cost — the common case after warmup).
   - First-touch path: if the symbol's margin type is UNKNOWN/wrong AND this is an entry (order is not reduce_only and the account shows the symbol flat), fire a **single bounded, fully-guarded** `set_margin_type` (never raises into submit; on any error log + proceed), update cache, then `super()`. A reduce-only order (stop/exit) NEVER triggers a set (symbol has a position → would -4048) — just proceeds.
   - This guarantees a symbol is ISOLATED before its FIRST entry, covering the dynamic universe, at one cached REST call per new symbol per process.

### G0-B · Account-margin gate (defence-in-depth; native)
Replace the dead NS `margin_ratio_ok` with a check fed by NT-core's own `MarginAccount` state (`available_balance` / margins already parsed in `_update_account_state`, execution.py:195-201) — reuse NT-core `RiskEngine` notional/margin checks where possible rather than a bespoke gate. Under ISOLATED this is per-position; keep as a backstop. (Lower priority than G0-A; can be a follow-up sub-item.)

### G0-C · Live migration (operator-gated; no auto-flatten)
Existing open CROSS positions can't flip (-4048). New entries post-deploy are ISOLATED automatically (G0-A). Existing CROSS positions migrate only as they close+re-open; the adapter logs/exposes an **operator report of symbols still CROSS**. NO automatic flatten (destructive).

### Universality + net-deletion
- Every futures strategy using the Binance adapter gets ISOLATED with ZERO strategy code — universal by construction.
- DELETE the NS bespoke margin path (S6/S1 `_apply_regime_leverage_all` margin-type args + the out-of-band `set_symbol_leverage` marginType POST) in the same change-set — the adapter now owns it (net-deletion per §5 rule 4). `futures_risk` may retain leverage-only if still needed, or be removed if fully subsumed.

## 4. Risks / adversarial seeds
- **R-a (hot path):** the `_submit_order` override adds an awaited REST call on first-touch — must be cached (one-time/symbol), bounded-timeout, and NEVER raise/delay beyond that into the entry path. Cache hit = zero cost. Verify no deadlock with the retry_manager/async submit.
- **R-b (-4048 completeness):** confirm a resting hard_floor stop on an otherwise-flat symbol -4048s the change; if so first-touch only works when truly no resting orders (true for a brand-new entry). Existing positions → migration (G0-C).
- **R-c (ISOLATED more liquidation-prone individually):** each position now stands on its own margin vs the shared pool — confirm per-position isolated margin (leverage + pre-sizing reducer) is adequate; forcing ISOLATED must not itself trigger liquidations CROSS was absorbing. Quantify.
- **R-d (connect robustness):** the -4048-guard MUST convert the existing TaskGroup-abort into per-symbol tolerance, else G0 itself becomes a connect-freeze risk.
- **R-e (position/hedge mode):** interaction with One-way vs Hedge position mode and Multi-Assets margin mode — verify `set_margin_type` semantics under each.
- **R-f (spot untouched):** enforcement lives in the FUTURES client only; spot (S11) unaffected.
- **R-g (recompile):** nautilus_core change → runner recompile to deploy (like TRADING_HALT #104); operator-gated.

## 5. Acceptance (runtime evidence)
- Behavioural tests (NT-core): default-margin enforcement sets ISOLATED for a flat symbol; swallows -4046/-4048 without aborting connect; `_submit_order` first-touch sets once then cache-hits; reduce-only never triggers; spot path untouched.
- Live (operator-gated, post-recompile): fresh S4/S5/S8 entry shows `marginType=ISOLATED` on venue; connect survives a symbol with an open CROSS position (no abort); operator report lists remaining-CROSS symbols.

## 6. Sequencing / deploy
Core-native change → **recompile runner** → operator-gated rate-aware fleet restart (same pipeline just exercised for TRADING_HALT #104). G0 ships before G3 (co-host amplifies shared-CROSS risk). Independent of G1/G1a/G2.

## 7. Adversarial review (R1) — VERDICT + resolutions (source-verified)
**Verdict: direction sound, hook CONFIRMED NECESSARY, but NOT implement-as-was-written until C1-C3 fixed.** Decisive answers: (Q1) the `_submit_order` override is safe — orders run as independent asyncio tasks (`live/execution_client.py:269-274`), `RetryManagerPool.acquire()` never blocks — **with 3 mandatory conditions**; (Q2) `/fapi/v1/symbolConfig` returns ONLY account-configured symbols (Binance 2024-09 restructure), and `_update_account_state` is **connect-only (no periodic refresh)** → the submit-path hook is the SOLE dynamic-universe coverage (load-bearing, cannot be dropped).

| ID | Sev | Resolution folded into design |
|---|---|---|
| **C1** | CRIT | Override MUST wrap first-touch in `try/except BaseException`, log once, and **unconditionally** `await super()._submit_order(command)`. Rationale: `generate_order_submitted/rejected` live INSIDE `_submit_order_inner` (base execution.py:831/858); a raised BinanceError kills the task in `_on_task_completed` → order neither submitted nor rejected = **silently lost**. Never re-raise into submit. |
| **C2** | CRIT | First-touch REST wrapped in `asyncio.wait_for(set_margin_type(...), timeout≈3s)`; on timeout log + proceed. Cache-once per symbol/process so it never repeats (no per-submit latency after warmup). |
| **C3** | CRIT | Rewrite the connect-time `_margin_types` application from the unguarded `TaskGroup` (futures/execution.py:217-228, which re-raises an ExceptionGroup on -4048 → aborts `_update_account_state` → `_set_connected(True)` never runs = **connect-freeze on first symbol-with-position**) to **per-symbol guarded** (`gather(return_exceptions=True)` + per-result handling); swallow -4046/-4048, log once, continue. MUST ship in the SAME change that adds `futures_default_margin_type`. |
| **H1** | HIGH | "flat" is NOT derivable from the account snapshot (`/fapi/v2/account` has no per-symbol positions array). Gate connect-time sets on `positionRisk` (via existing `_get_binance_active_position_symbols`) + accept -4048-swallow for the open-order case; document precisely. |
| **H2** | HIGH | Even a position-flat symbol can have a resting order (pre-placed hard_floor stop, or a SIBLING strategy on the same symbol) → -4048 on first-touch. Swallow, log once, **cache as "unable" (do NOT retry every submit)**, proceed; symbol stays CROSS until truly flat+orderless (→ G0-C migration). |
| **H3** | HIGH | ISOLATED removes the shared-CROSS buffer → a position CROSS was carrying on account equity can liquidate on its own isolated margin. **G0 can itself create liquidation risk.** Do NOT flip existing positions (G0-C defers). Before fleet-enable: quantify per-strategy that isolated margin @ current leverage + pre-sizing reducer survives expected adverse excursion; **per-strategy operator sign-off required.** |
| **H4** | HIGH | Multi-Assets Mode changes per-symbol margin semantics (`set_margin_type` can be rejected). Query/assert single-asset mode at connect, or add Multi-Assets errors to the handled set. (One-way vs Hedge is fine — margin type is symbol-level.) |
| **M1** | MED | Enum is `BinanceFuturesMarginType.CROSS` (value `"CROSSED"`) — compare `symbolConfig.marginType != desired.value`. |
| **M2** | MED | No periodic refresh exists (corrected in §2). Hook is sole dynamic coverage. |
| **M3** | MED | RiskEngine has `max_notional_per_order` but NO maintenance-margin/liquidation-distance check — G0-B must be a bespoke per-position check from `MarginAccount` state, kept as explicit follow-up (don't oversell RiskEngine). |
| **L1** | LOW | Net-deletion of NS `set_symbol_leverage` also drops the LEVERAGE POST (same symbolConfig coverage gap for new symbols). Confirm leverage coverage for new symbols before deleting, or retain `futures_risk` leverage-only. |

**Implementation gates (locked by R1):** (1) C1+C2+C3 land together in the core change; (2) H1/H2 flatness+resting-order handling is swallow-and-proceed, never block an entry; (3) H4 assert single-asset mode; (4) **H3 per-strategy sizing sign-off BEFORE fleet-wide enable** (config flag defaults OFF; enable per node after sign-off).

---

## 8. IMPLEMENTATION STATUS (2026-07-02) — code-complete, flag OFF, runtime-unproven live

Implemented in the NT-V3 repo (single repo; `nautilus_core` is NOT a submodule) on branch
`phase-g0-margin-safety-impl`, commit `baa4f6e`. **Flag defaults OFF → zero live behaviour
change until a node sets `futures_default_margin_type`.**

### What shipped (all in the Binance futures adapter)
- **`BinanceExecClientConfig.futures_default_margin_type: BinanceFuturesMarginType | None = None`**
  (`adapters/binance/config.py`). Per-symbol `futures_margin_types` still takes precedence.
- **Connect-time enforcement** (`_update_account_state` → `_enforce_default_margin_type`):
  per-symbol guarded loop over `symbolConfig`; flat CROSS symbols switch to the default,
  positioned/order-bearing symbols are left for G0-C migration and summarised in an operator
  WARN (`remaining_cross`). The old unguarded margin `TaskGroup` (connect-freeze on first
  -4048) is removed. The explicit `futures_margin_types` loop is also de-TaskGroup'd + guarded.
- **Submit first-touch** (`_submit_order` override → `_ensure_default_margin_type_before_submit`):
  bounded (3s `wait_for`), cached, fully-guarded switch before a new symbol's first entry —
  the SOLE dynamic-universe coverage since `symbolConfig` is connect-only. Reduce-only orders
  and cache/override hits short-circuit with zero cost.
- **Guarded switch helper** (`_try_switch_margin_type`): `-4046` already-set → cached done;
  `-4047`/`-4048` not-flat → cached "unable" (no per-submit retry, migrate when flat);
  generic error → logged, cached-unable only on the submit path; `CancelledError` re-raised.

### R1 gates → status
- **C1 MET** — override forwards the order unconditionally; `except Exception` + `CancelledError`
  re-raise is strictly safer than R1's literal `except BaseException` (preserves cancellation).
- **C2 MET** — `asyncio.wait_for(..., timeout=3.0)` + cache-once.
- **C3 MET** — per-symbol guarded connect loop; ships with the config field in the same change.
- **H1/H2 MET** — connect flatness via `positionRisk`; -4047/-4048 swallow-and-proceed, never blocks.
- **H4 MET (as scoped)** — no multi-assets query endpoint exists in NT-core; a multi-assets
  rejection is swallowed by the guarded catch-all and the order proceeds (fail-safe).
- **M1 MET** — `symbolConfig.marginType.upper() == desired.value` (symbolConfig returns uppercase).
- **H3 (operator gate)** — flag defaults OFF; per-strategy sizing sign-off required before enable.

### 2×2 review (CLAUDE.md §1)
- **R1 adversarial (3 parallel lenses: async-runtime / correctness / gate-compliance)** → 3 HIGH,
  all closed in commit `baa4f6e`:
  - **F1** — handle `-4047 THERE_EXISTS_OPEN_ORDERS` identically to `-4048` (resting-stop case;
    was falling to generic-error handling).
  - **F2** — guard the `positionRisk` precondition in `_enforce_default_margin_type` so a raise
    (e.g. `-1003` storm) can never abort `_update_account_state` → connect-freeze. R1's async lens
    caught that the C3 fix had re-opened the freeze class one line up via this new unguarded call.
  - **F3** — explicit `futures_margin_types` per-symbol pins now take precedence over the default
    on BOTH connect and submit paths (were being flipped back to the default).
- **R2 adversarial (fix delta)** → **CLEAN**, zero new findings.
- Gate-compliance lens independently confirmed all C1/C2/C3/H1/H2/H4/M1 + flag-OFF MET.

### Test / build evidence
- **20 behavioural tests** (`tests/integration_tests/adapters/binance/test_execution_futures_margin_type.py`)
  green; **396 Binance adapter suite** green; ruff + format clean. (Run under the source `.venv`
  py3.13 with built extensions; `-o addopts=""` to bypass the CI-only pytest plugins.)
- **DoD remaining (operator-gated):** runner recompile (deploy artifact) → live evidence of
  `marginType=ISOLATED` on a fresh S4/S5/S8 entry + connect surviving a symbol with an open CROSS
  position. Enablement is a separate NS `run.py` change (set `futures_default_margin_type=ISOLATED`
  per node) gated on the H3 per-strategy sizing sign-off.

### Deferred (R1 MED/LOW, operator-approved defer)
- **F4** richer operator report of the full still-CROSS / `_margin_type_unable` set (→ G0-C follow-up).
- **F5** timeout-after-venue-applied cache divergence (harmless re-check).
- **F7** connect loop kept **sequential** (not `gather`) — safer vs the `-1003` two-IP-storm history.
- **F8** a symbol positioned at first-touch stays CROSS until the next reconnect (G0-C migrates it).
- **F9/F10/F11** dead `-4046` branch (harmless), M1 positionRisk-lowercase latent trap, multi-assets
  observability.
