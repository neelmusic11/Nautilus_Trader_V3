# Phase G — Plan Audit (detailed + adversarial + edge-case, NT-core-verified)

**Status:** AUDIT — 2026-06-23. Four independent adversarial lenses against the real NautilusTrader codebase (installed wheel + vendored core), the NT-V3/NS source, and Binance/Bybit/NautilusTrader docs. Audits: [`10a` design](10a_PHASE_G_DESIGN_MULTIBROKER_NODE_MODEL.md) + [`10b` execution plan](10b_PHASE_G_EXECUTION_PLAN.md) under signed [`10_PHASE_G.md`](10_PHASE_G.md). Every finding carries file:line and/or a web reference.

> **Verdict.** The plan's NT-engine assumptions are largely **correct** (one node hosts N strategies; one exec/data client + one user-data stream per venue; order-id/cache-position-id namespacing; WS subscription dedup; Bybit/OKX factories ship in 1.224.0). But the plan **understates scope and risk in the NT-V3 application layer** and contains **one CRITICAL safety gap**. **Net: G3 (co-hosting) must be blocked behind the margin-safety + bridge-refactor work below; G1 (WS-primary) must be re-scoped from "config change" to a correctness workstream; Stage-2 estimate ~doubles.** No plan section is fatally wrong, but several "no rework / config revert / transparent" claims are false and are corrected in 10a/10b alongside this audit.

Severity legend: 🔴 CRITICAL (safety / blocks a step) · 🟠 HIGH (blocks-merge-class) · 🟡 MEDIUM · ⚪ LOW.

---

## 0. Version / which-core-runs (cross-verified)
- Installed `nautilus_trader.__version__ == 1.224.0`; vendored `nautilus_core/VERSION == 1.224.0` (tag `v1.224.0`, SHA `076fe374…`). Plan's "1.224.0" ✅. The `Cargo.toml 0.54.0` is the Rust workspace version, not a mismatch.
- **Live runs the `local` (vendored-patched) core**, not the installed pristine wheel: `scripts/start.sh:27` forces `NT_CORE_BUILD_MODE=local`. The vendored core carries **two Binance-only patches** (`PATCHES.md` §01 spot-wallet position-reports, §03 native-report-adoption). **The installed wheel an auditor reads is PRISTINE (no patches)** — e.g. `spot/execution.py` 262 lines (pristine) vs 414 (patched). ⚠ Any analysis off site-packages under-represents the live reconciliation REST load (patch 03 *amplifies* the position-check path).
- ⚠ **Footgun:** the SDK's own `client.py:109` defaults `NTV3_NT_CORE_BUILD_MODE="vendor"`, and `_supports_managed_reduce_and_reconciliation()` returns True **only** for `{local, release-wheel}` (`client.py:112-114`). Live is saved by `start.sh` forcing `local`; **any path not through start.sh (bare `run.py`, dev, a new co-hosted overlay missing the build arg) silently lands in `vendor` mode → managed reduce + reconciliation DISABLED.** New Phase-G overlays MUST preserve the `local` build arg. (Future branch FB-12.)

---

## 1. 🔴 CRITICAL — "per-strategy capital isolation" is an accounting fiction over a shared cross-margin liquidation surface (blocks G3)

**Challenged claims:** 10a:8 "per-strategy isolation … account-level balance growth does NOT rescale siblings"; 10a:66 "boot contract `SUM(initial_equity) ≤ balance` … prevents silent over-leverage"; 10a:120 acceptance "per-strategy `equity_snapshots` isolation verified."

**Reality (file:line):**
- The live co-hosting candidates **S4/S5/S8/S11 never set a margin type or call `set_symbol_leverage`** → they inherit Binance's account default = **CROSS margin** (only the shelved S6 / VisionDonchian set ISOLATED: `AdaptiveTrendV11_NT.py:146-153`). Under cross margin there is **one wallet, one maintenance-margin threshold, one account-wide liquidation engine** that ignores our `strategy_id` partition → **strategy A's drawdown can liquidate strategy B's positions.** Co-hosting *concentrates* 4 strategies onto one liquidation surface — the opposite of isolation.
- `get_strategy_equity` (`futures_risk.py:357-400`) = `initial_equity (YAML constant) + own realized tally + own uPnL`; it **never reads the real wallet/free/maintenance margin**. The only gate that could (`margin_ratio_ok`, `futures_risk.py:490`) **has ZERO callers** (dead code).
- `SUM(initial_equity) ≤ balance` is a static notional check — constrains neither leverage nor concurrent margin draw nor the maintenance threshold. Four levered strategies sized to "their" allocation can collectively drive the account margin ratio to liquidation while every `equity_snapshot` looks healthy. The acceptance criterion validates the *fiction*, not the *risk*.

**Severity 🔴 (live-money safety).** **G3 blocker.** Minimum before any co-host deploy:
1. Force **ISOLATED** margin for every co-hosted strategy (plumbing exists: `run.py:1487` `futures_margin_types`, `nui_bridge_actor.py:461`).
2. Add a **real account-margin-ratio gate** fed by actual free margin (resurrect/extend `margin_ratio_ok`, evaluated across the *sum* of co-hosted exposure).
3. Reframe acceptance: prove a simulated hard drawdown in one co-hosted strategy does NOT move siblings' liquidation prices or trigger sibling liquidations.

Refs: [Binance cross vs isolated margin](https://www.binance.com/en/support/faq/how-to-switch-between-the-cross-margin-and-isolated-margin-modes-360038075852) · [Isolated/Cross FAQ](https://www.binance.com/en/support/faq/detail/7e5f04b86f124776bb1c784973769ade).

---

## 2. 🟠 HIGH findings

### H-1 — The bridge is single-strategy AS-BUILT; co-hosting needs a multi-strategy bridge refactor the plan does not scope.
10a:54 claims "Bridge actor: N → 1 … filters by strategy_id." But `nui_bridge_actor.py` is constructed with ONE `config.strategy_id` (`:566`) used for per-position recon `WHERE strategy_id=%s` (`:1095-1096`), PG metadata writes (`:714`), command topics (`:915,1006`), account_type. `run.py:1902-1911` wires one bridge bound to one strategy_id. Only the order/position **event** path is wildcard (`events.order.*`). **Co-hosting requires either N bridges (defeating "one atomic per-account fetch") or a bridge that holds a SET of strategy_ids and scopes every PG query/command/recon to it — new work the plan treats as existing.** (FB-1)

### H-2 — The ownership-token filter is UNSAFE on shared accounts — co-hosting makes the 2026-06-21 incident class the DEFAULT, not "structurally reduced."
10a:53 claims co-hosting "structurally reduces the cross-strategy-orphan ambiguity." Backwards for the per-strategy filter: `log_truth.py:33-41,77-83` carries an explicit WARNING that the fleet-wide `STRATEGY_PREFIX_TOKENS` union default "will admit any sibling strategy's position as owned"; callers on a shared account MUST pass an explicit per-strategy subset. Co-hosting makes shared-account *universal* → the exact missing-prefix-token mislabel that caused the 2026-06-21 NULL-pnl incident becomes the default condition unless per-strategy token scoping is enforced everywhere. (Only the fleet-scoped bridge L3 projector is safe with the union.) (FB-2)

### H-3 — Same-class co-hosting CRASHES the node without explicit unique ids — an undocumented prerequisite.
`strategy.pyx:148-149`: an unset `strategy_id` defaults to `{ClassName}-{order_id_tag}`. Two instances of the same class (e.g. two ElliotV5HO) with no explicit `strategy_id`/`order_id_tag` collide → `trader.add_strategy` raises RuntimeError (`trader.py:416`). This is the ElliotV5HO_NT-000 commingling class (MEMORY Phase E.5). **Co-hosting REQUIRES explicit unique `strategy_id` + `order_id_tag` per config + a boot-time uniqueness assertion; the LD-22 parity gate can't even start until this exists.** (FB-3)

### H-4 — Cache calls default CROSS-STRATEGY-VISIBLE under co-hosting (silent correctness break).
`Cache.positions_open()`/`orders()` accept an optional `strategy_id` filter but **default to unfiltered** (`cache.pyx:5362-5369,4456`). Any strategy call site doing `self.cache.positions_open()` (no `strategy_id=self.id`) will, once co-hosted, see **siblings'** positions → corrupts sizing, exposure, kill-switch. Every strategy + shared call site must be audited. (FB-4)

### H-5 — G1's central premise mis-sized: NT 1.224 DISCARDS the WS position payload; "demote REST" removes the only independent position truth.
WS carries full ORDER/fill truth (`futures/schemas/user.py:270-560`), so order REST can be demoted ✅. **But `handle_account_update` (`futures/schemas/user.py:159-168`) calls `generate_account_state(balances=...)` and DISCARDS the `ACCOUNT_UPDATE.a.P[]` position array.** NT position truth is reconstructed only from order fills (WS) + REST `positionRisk` cross-check. Demoting REST removes the *only* independent position cross-check → a missed fill = silent position divergence. The plan frames G1 rollback as "config revert (LD-31)" — **correct for orders, wrong for positions.** Honestly demoting position REST needs a new NT-core patch to consume WS positions (PATCHES-class effort), not a `run.py` edit. (FB-5)

### H-6 — The `-1003` root cause is UNVERIFIED; live reconciliation may already be off/scoped, so G1 could fix nothing.
`run.py:455-509`: continuous reconciliation is gated on the trusted build AND `reconciliation_instrument_ids`; `position_check_interval_secs` is set None when that list is empty (`:503-507`). The dominant per-IP weight on a 6-container/1-IP fleet is plausibly **klines/market-data + 6× simultaneous startup-recon bursts on fleet restart**, NOT steady-state position checks. **G1 must first decompose the `-1003` by endpoint (per IP, across all containers) to prove reconciliation is the source** — else it's implemented perfectly and `-1003` persists. (FB-6) Compounded by: the G1 soak runs on **demo, where order weight ≈0 and RAW_REQUESTS ≈300k/5min** ([testnet limits](https://deepwiki.com/binance/binance-spot-api-docs/10.2-testnet-features-and-limitations)) → a passing demo `-1003` soak proves almost nothing about live VIP-0. (see H-8)

### H-7 — Multi-broker "no rework" claims are FALSE at the writer/symbol layer; G6 ~doubles.
10a/10b claim PG schema (`venue` columns) + symbol format + kill-switch tokens are "already parametric, no rework." Refuted:
- Bridge SQL writers **hardcode the literal `'BINANCE'`**: `nui_bridge_actor.py:2979, 3314, 4008` (`VALUES (…, 'BINANCE', …)`) + default `:2675`. A Bybit node would write Bybit positions tagged `venue='BINANCE'` → corrupts the proposed `(strategy_id, venue)` key. (FB-7)
- Hardcoded `-PERP`/`.BINANCE` string checks: `nui_bridge_actor.py:1082-1088, 4727, 5320`. Bybit uses `-LINEAR`/`-INVERSE`/`-SPOT` suffixes ([NT Bybit docs](https://nautilustrader.io/docs/latest/integrations/bybit/)) → silent mis-handling. (FB-8)
- `venue_binance.py` (751 lines) is **~100% Binance-API-shaped** (query-string HMAC/Ed25519 signing, `/fapi/*` endpoints, `positionAmt` schemas, `1000PEPE` multiplier map). `BybitVenueAdapter` is a from-scratch Bybit V5 client (HEADER signing `X-BAPI-*`, `/v5/*` endpoints, `category=linear`, `result.list[]`/`positionIdx`). **G6 realistic ~10–15d, Stage 2 realistic ~4–6 weeks, not 5–7d / 2–3 weeks.** (FB-9)
- Bybit has **NO listenKey-per-account constraint** (~100 private WS/key, [Bybit WS connect](https://bybit-exchange.github.io/docs/v5/ws/connect)) → **node-per-account co-hosting is a Binance-specific necessity, not universal.** The plan over-constrains Bybit. Bybit spot has **no reduce-only** (`bybit/execution.py:723-724`); Bybit demo has **no WS Trade API** (testnet does).

### H-8 — demo→live is a one-line footnote, not a gated high-risk event.
10b:111 is the only mention. Missing: live = **VIP-0** (1,200 ord/min + 300/10s + 2,400 weight/min, tightest tier exactly when the fleet is largest); demo/live are **separate accounts/balances/positions** (capital contract must be re-validated on the funded live balance; positions don't migrate); Binance **recommends IP-whitelisting live keys** AND **keys without an IP restriction expire after 30 days** ([QuotaGuard](https://www.quotaguard.com/blog/binance-api-ip-whitelist-cloud-static-ip)) — coupling the dedicated-IP sub-option to live-key longevity; `docker-compose.yml:78-81` wires empty `binance_live_*` placeholders with no IP binding/rotation runbook. The G1 `-1003` soak (H-6) is also invalid on demo. (FB-10) Refs: [Binance Futures rate limits / VIP tiers](https://www.binance.com/en/support/faq/rate-limits-on-binance-futures-281596e222414cdd9051664ea621cdc3).

### H-9 — Kill-switch flatten is account-wide under co-hosting (node-shared cache, no strategy filter).
`nui_bridge_actor.py:1268-1276` iterates `self.cache.orders_open()` with **no `strategy_id` filter**. With one bridge per node (10a:54), a kill-switch NOTIFY — autonomous (one strategy's daily-loss breaker) or operator — cancels/flattens **all four co-hosted strategies.** Given the 2026-06-21 false-trip incident, an account-wide flatten triggered by one strategy's metric is a live-money hazard. Must scope the flatten to the triggering `strategy_id` + define "kill strategy" vs "kill account" semantics. (FB-11)

---

## 3. 🟡 MEDIUM findings

- **M-1 Doc inconsistency — `-1109` cap.** `10_PHASE_G.md:10,49,64` still say "≈8 concurrent streams/account" (kept even as a live acceptance artifact at :64, inherited by 10b via "Inherits §G.5") while 10a:19,74 establish "ONE listenKey/account." The "≤4/account is safe" claim is now **moot for `-1109`** (one-node = one stream regardless). The ≤4 lock's only real justification is the **order rate-limit** (1,200/min ÷ strategies under live VIP-0) + ops blast-radius — NOT the stream cap. **Re-justify ≤4 against live VIP-0 order rate; purge the ≤8 framing.** (FB partially in H-8.)
- **M-2 Reconnect = silent fill-loss hole.** On WS reconnect/24h-disconnect/listenKey-expiry, NT does NOT run an execution REST catch-up (`adapters/binance/websocket/user.py:251-307`) — fills during the gap are lost until the (now-demoted) reconciliation catches them. Recovery failure (`_is_recovery_failed`, `:264-306`) silently leaves the node with **no user-data stream** and no NT-core alarm. **G4's "reconnect hardening" covers upnl-quote subscription replay, NOT execution-fill catch-up — different problem.** (FB-13)
- **M-3 G4 cites a handler that does not exist, with wrong line numbers.** 10a:103/10b:64 reference `nui_bridge_actor.py:5335/5340` + retrying `RuntimeError(Cannot send text: connection not active)`. Actual subscribe calls are **5439/5444**; **no such RuntimeError/retry exists in the file (grep = 0).** G4(a) must be *authored*, not "hardened." (Corrected in 10a/10b.)
- **M-4 Patch 03 (native-report adoption) is venue-AGNOSTIC** → will fire for Bybit positions too (the documented cross-strategy phantom-adoption vector, PATCHES §03 DOGE 2026-05-01). Co-hosting reduces it within a node but its Bybit behavior is untested → re-validate the vendored patch set against Bybit. (FB-14)
- **M-5 Operational-ease is one-directional.** Co-hosting makes these HARDER (unaddressed): restart-one-strategy = bounce the node (all 4); crash/OOM takes down 4 not 1; per-strategy resource limits/OOM-attribution dissolve; log interleaving. BP-002 verbs: pause/resume survive (soft, strategy_id-routed) but **start/stop are container/process ops** — no per-strategy process start/stop in a shared node (NT-core has no hot strategy add/remove — verify). Plan must state per-verb semantics under co-hosting. (FB-15)
- **M-6 Anti-drift gaps.** (a) G3's LD-22 parity gate has **no golden-baseline-capture step** (rule 6: capture solo-run-per-strategy BEFORE co-hosting — it doesn't exist as a step). (b) G1 changes live reconciliation but has **no forensic-capture-before step** (rule 9; the cited `_forensics/2026-06-11` baseline pre-dates the current live set). (c) **Sequencing inversion:** G4(a) reconnect hardening is a *risk-predecessor* of G3 (co-hosting makes one shared stream load-bearing) but is ordered *after* G3. (FB-16)
- **M-7 Funding/commission mis-attribution.** Funding fees + commissions are charged at the **account** level; per-strategy `equity_snapshots` are computed from own fills. Co-hosting makes this a systematic per-strategy PnL mis-attribution (the `funding_adjustments` path is dormant per MEMORY). (FB-17)
- **M-8 Clock model.** The plan's "shared clock blocks siblings" (10a:81) is right-conclusion/wrong-mechanism: each strategy gets its OWN Clock (`trader.py:422`); the shared resource is the single asyncio **event loop** (`live/node.py:65-79`). One synchronous/blocking `on_bar` stalls all siblings **and** the user-data WS keepalive on that loop → listenKey-expiry/`-1109` cascade. Verify strategies truly offload blocking PG/NUI I/O. (FB-18)

---

## 4. ⚪ LOW / consistency
- **L-1** `≤5/broker` vs `≤4/account` never reconciled (a 1-account broker is both). (clarity)
- **L-2** `(strategy_id, venue)` uniqueness constraint is "Optional" (10b:101) but should be mandatory post-co-hosting (attribution) — and only after H-7's writer fix.
- **L-3** Acceptance criteria don't fully match across 10a §8 / 10b / §G.5 (e.g. 10a omits the reconnect-hardening acceptance 10b:68 has).
- **L-4** 10a:25 "run.py already builds the list (no rework)" undersells G2; 10b correctly sizes it as real work (CLI multi-config, account-overlay YAML, N configs, N NUI clients, N bridge scopes). G2 is NOT small.
- **L-5** Verified-OK (no action): order-id namespacing (`generators.pyx:138-150` + `trader.py:407-420` duplicate guard); NT-cache position-id embeds strategy_id (NETTING `engine.pyx:1524`, HEDGING `generators.pyx:316-320`); WS subscription dedup (`data/engine.pyx:1191`); one user-data stream per exec client (`adapters/binance/execution.py:346`); Bybit/OKX live factories present (`adapters/bybit/factories.py:146,214`).

---

## 5. Future branches needing development (consolidated)
| ID | Branch | Gates |
|---|---|---|
| FB-1 | Per-node **multi-strategy bridge** (set of strategy_ids; scope all PG/command/recon) | G3 blocker |
| FB-2 | **Per-strategy `STRATEGY_PREFIX_TOKENS` subset** enforcement on shared accounts | G3 blocker |
| FB-3 | Mandatory explicit **`strategy_id`+`order_id_tag`** per co-hosted config + boot uniqueness assert | G3 blocker |
| FB-4 | Audit/fix every **`cache.*` call to pass `strategy_id`** under co-hosting | G3 blocker |
| FB-5 | **WS position-truth patch** (consume `ACCOUNT_UPDATE.P[]`) so position REST can be honestly demoted | G1 (positions) |
| FB-6 | **`-1003` endpoint-decomposition harness** (per-IP weight by endpoint, all containers) | G1 prerequisite |
| FB-7..9 | De-hardcode `'BINANCE'` SQL writers + `.BINANCE`/`-PERP` checks; **per-venue symbol normalization**; **BybitVenueAdapter** (V5 signing/endpoints/schemas) | Stage 2 |
| FB-10 | **demo→live cutover runbook** (VIP-0, ISOLATED margin, IP-whitelist + 30d key expiry, capital re-validate, re-soak on live) | live switch |
| FB-11 | **Kill-switch flatten scoping** to triggering strategy_id + kill-strategy-vs-account semantics | G3 / safety |
| FB-12 | Align SDK build-mode default (`vendor`) with start.sh (`local`) so new overlays don't disable reconciliation | Stage 1 |
| FB-13 | **Post-reconnect execution catch-up** (throttled REST) + recovery-failure alerting/retry | G1/G4 |
| FB-14 | Re-validate vendored patch 03 (native-report adoption) against Bybit | Stage 2 |
| FB-15 | **Co-hosting operations addendum** (per-strategy logs, node resource limits + attribution, per-verb lifecycle semantics, restart-one-in-shared-node) | G3 ops |
| FB-16 | Golden-baseline capture (G3) + forensic capture (G1) + re-order G4(a) before/with G3 | discipline |
| FB-17 | Per-strategy funding/commission attribution under one account (or document accepted mis-attribution) | accuracy |
| FB-18 | Verify strategies offload blocking I/O off the shared event loop (keepalive starvation) | stability |

## 6. Margin-mode finding for the live set (capital safety)
S4/S5/S8/S11 (live co-hosting candidates) set **no margin type** → inherit **CROSS** (only shelved S6/VisionDonchian set ISOLATED). `margin_ratio_ok` (`futures_risk.py:490`) is **dead code** (zero callers). **This is a live-risk fact independent of co-hosting** and the #1 prerequisite for G3.

---

## 7. Recommended plan changes (applied to 10a/10b alongside this audit)
1. 🔴 **Add a G0 safety prerequisite to Stage 1:** force ISOLATED margin for co-hosted strategies + a real account-margin gate; G3 blocked until done (FB-1..4, FB-11, §1, §6).
2. 🟠 **Re-scope G1** from "config change / config-revert rollback" to a correctness workstream with its own 2×2, gated on `-1003` endpoint decomposition (FB-6) + a position-truth decision (FB-5).
3. 🟠 **Re-size Stage 2** (G6 ~10–15d; Stage 2 ~4–6 wks) and replace "no rework" with the concrete writer/symbol/signing work (FB-7..9); note Bybit doesn't need node-per-account.
4. 🟠 **Promote demo→live to a gated plan item** (FB-10).
5. 🟡 **Fix the factual errors** (G4 line numbers + non-existent handler; ≤8-stream cap → 1-listenKey; build-mode footgun) and **add references per step**.
6. 🟡 **Add the missing discipline steps** (golden baseline for G3; forensic capture for G1; re-order G4(a)).

*This audit is the §1-2×2-equivalent adversarial pass for the Phase G plan itself. Implementation remains hard-gated; the CRITICAL margin finding (§1) blocks G3 regardless of go-ahead.*
