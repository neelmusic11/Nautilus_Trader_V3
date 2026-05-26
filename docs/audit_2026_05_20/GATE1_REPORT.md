# GATE 1 — Phase 0 Inventory Report

**Date:** 2026-05-20
**Scope:** `/home/neelesh/NT-V3` + `/home/neelesh/Nautilus_Strategies` (read-only)
**Status:** Phase 0 complete. Awaiting confirmation before Phase 1 deep dives.

---

## 1. Headline numbers

| Metric | Value | Source |
|---|---|---|
| **Change-Amplification (files touched to register+deploy 1 strategy)** | **8 floor / 11 ceiling** | `03_change_amplification_trace.md` |
| **Config sources that must agree for 1 strategy** | **15** (9 mandatory + 6 conditional) | `02_config_source_map.md` §4.2 |
| **Distinct config source *types*** | ~20 | `02_config_source_map.md` |
| **Total config files in both repos** | ~140 | `02_config_source_map.md` |
| **Package-to-package edges** | 23 (190 import statements) | `01_component_inventory.md` |
| **Active design/architecture docs** | 47 markdown files | `00_docs_inventory.md` |
| **Total Python LoC (NT-V3 + Strategies, excl. vendored)** | 134,779 LoC across 330 files | `01_component_inventory.md` |
| **NT-V3 platform commits required to add a strategy** | **0** (declarative plug-in) | `03_change_amplification_trace.md` |

The story the numbers tell: **registration is genuinely declarative — only 8 files get edited and zero of them are in NT-V3 platform code — but the 8 files sit on top of 15 latent config sources that must stay in sync, and several of those sources have 5 independent loaders each.** The fragmentation lives below the seam, not at the seam.

---

## 2. Reconciliation: "8 files" vs "15 sources" vs "too many places"

Two phase-0 agents produced apparently contradictory counts. Both are correct; they measure different things:

- **A1f (Change-Amplification):** counts files actually *edited* per strategy add — this is the operational reality, **N=8 floor**. The 2026-05-17 commit `298b8cf` added 4 strategies with zero NT-V3 commits.
- **A1e (Config-source map):** counts distinct config sources that *must agree* across the system — this is the drift surface, **15 sources**. Examples: PG DSN has 5 independent loaders; the strategy_id string lives in 5 places (overlay env, YAML `nui.strategy_id`, dataclass default, PG init SQL, runtime UPSERT).

The user's stated complaint ("too many small scattered components") is consistent with **A1e**, not A1f. The headline is therefore not "8 files" alone — it is **"8 files riding 15 latent sources, with no enforced cross-source consistency check."**

---

## 3. System map — actual component inventory

### 3.1 Layer counts

| Layer | NT-V3 | Strategies | Notes |
|---|---|---|---|
| entry (runner, CLI, docker-entrypoint) | ~10 | 1 (`run.py`) | |
| strategy (concrete) | 0 | 27 | NT-V3 ships zero strategies — BYOS confirmed |
| shared (mixins, gates, helpers) | ~25 (orphaned) | 41 (live) | **Duplication — see §5** |
| infra (DB, bridge, exchange) | ~50 | ~15 | bridge appears in both repos |
| nui (control surface) | 28 (23 py + 5 web) | 0 | NUI is NT-V3-only as intended |
| test | ~25 | ~55 | |
| build/ops | ~110 | ~15 | |
| **Total .py** | **129 / 51,781 LoC** | **201 / 82,998 LoC** | |

### 3.2 Top 5 god-modules

| Path | LoC | Fan-in | Risk |
|---|---:|---:|---|
| `NT-V3/nui/manager/ui_assets.py` | 6,727 | 1 | Inlined HTML/JS dashboard — concentrated, but isolated |
| `NT-V3/strategy_actor/shared/nui_bridge_actor.py` | 5,622 | 1 | **Orphan duplicate** — only `tests/test_nui_bridge_race_guard.py:33` imports it |
| `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` | 5,621 | ≥6 | Live copy used by ≥6 strategies via `ImportableActorConfig` |
| `NT-V3/nui/manager/manager.py` | 5,327 | 1 | FastAPI monolith; doesn't even reuse its own siblings (`auth.py`, `db.py`, `pg_endpoints.py`) |
| `Nautilus_Strategies/.../AdaptiveTrendV11_NT.py` | 4,250 | entry | Single strategy file |

### 3.3 Highest fan-in mixins (importer count)

`position_metadata_mixin.py` (15), `futures_risk.py` (13), `boot_checks.py` (11), `risk_state.py` (11), `order_lifecycle_mixin.py` (11), `position_id.py` (10), `daily_pnl_kill_mixin.py` (10) — concentrated in `Nautilus_Strategies/strategies/shared/`.

---

## 4. Intended-vs-actual divergence (testable claims for Phase 1)

11 claims extracted from docs, citation-anchored, ready for verification:

| ID | Claim | Citation | Phase 1 lens |
|---|---|---|---|
| C1 | Manager never writes PG | `ARCHITECTURE.md:550` | DB |
| C2 | NT Cache is truth, PG is projection | `ARCHITECTURE.md:554-557, 381-388` | DB |
| C3 | `live_trades.nt_position_id` is ownership key | `ARCHITECTURE.md:298-303` | DB |
| C4 | `strategies.d/` + `nautilus.strategy_id` label is the ONLY registration seam | `strategies.d/README.md:58-61` | Wiring |
| C5 | 5-mixin canonical MRO enforced by test | `MIXIN_ORDER.md:19-35, 88-99` | Architecture |
| C6 | 16-gate registry uniform across every YAML | `GATE_REGISTRY.md:3-4, 108-113` | Wiring |
| C7 | `_sl_on_btc_bar(self, high, low)` 2-arg signature | `STRATEGY_ARCHITECTURE.md:70` | Wiring/Adversarial |
| C8 | strategies + `nui/sdk` are read-only bind-mounts | `strategies.d/README.md:34-36` | Architecture |
| C9 | Phase 7 cancelled, bridge stays permanent | `ARCHITECTURE.md:1190` | Architecture |
| C10 | universe scope split + LUNA/LUNC/USTC hard-blacklist | `UNIVERSE_DISCOVERY.md:13-15, 46-47` | DB/Adversarial |
| C11 | bridge `_reconcile_open_pg_against_canonical` runs every cycle | `ARCHITECTURE.md:690, 662` | DB/Adversarial |

Plus 4 **doc-vs-doc divergences** already visible without code reading:

- **D-1** Bridge-actor source-of-truth duplication (two ARCHITECTURE.md sections disagree)
- **D-2** Stale manager port `8096` vs `8095` references
- **D-3** MRO retrofit incomplete despite WS-3 being marked "shipped"
- **D-4** README claims 4-strategy fleet; live state is 8 strategies

---

## 5. Already-visible smoke (red flags for Phase 1)

These came out of Phase 0 inventory work and **deserve confirmation** as findings in Phase 1 — not yet ranked, not yet quantified per the §5 finding format:

1. **Wholesale duplicate `shared/` directory.** `NT-V3/strategy_actor/shared/` mirrors `Nautilus_Strategies/strategies/shared/` — 25 of 26 filenames match; 10 confirmed *drifted* in content (`nui_bridge_actor`, `sl_gate_mixin`, `futures_risk`, `circuit_breaker`, `gates`, `hard_floor_stop`, `log_truth`, `position_reconciler`, `signing`, `symbol_normalization`); the rest appear byte-identical. NT-V3 copies have fan-in 0–1. **This is ~25,000 LoC of probable dead/divergent code.** (`01_component_inventory.md`)

2. **`gates.py` is 506 LoC of dead code in both repos** (fan-in 0).

3. **PG DSN read by 5 independent loaders** — already a documented incident class in memory.

4. **strategy_id string copied to 5 places** with no enforcing contract — any one being wrong breaks manager/PG/healthcheck silently.

5. **Cross-repo dependency violation:** `NT-V3/strategy_actor/shared/futures_risk.py:89` imports from `strategies.shared.signing` — the repo boundary is leaky.

6. **`strategy_league/` files are 2nd copies of live strategies** with significant drift (e.g., `MacheteV8b_NT.py` 1146 vs 1375 LoC); plus `S11/core/Copy_*.py` siblings of `core/*.py`; plus `Newstrategy4dcaCTL_NT.py` vs `..._Futures.py` near-duplicates.

7. **`telegram-relay` independently re-parses strategy YAMLs** (`ops/telegram-relay/queries.py:559-560`) — 7th place to keep in sync.

8. **Two emergency-fix patterns in memory** (PG DSN resolution; `_sl_on_btc_bar` 4-arg crash) are direct evidence of the multi-source-of-truth failure mode under live conditions.

---

## 6. Token budget

Phase 0 agent contexts (their own budget, not mine): 177k + 99k + 115k + 157k = **~548k tokens** consumed across the 4 parallel subagents.

Main-context (this conversation): healthy, comfortably under 1M cap. Phase 1 plan budgets:

- Phase 1 = 6 parallel specialist agents (A2 DB, A3 NUI, A4 Wiring, A5 Complexity, A6 Adversarial, +1 reserve). Estimated **~600–900k** in agent budgets, ≤150k added to main context.
- Phase 2 synthesis = ~100k main-context.

**No budget risk at current trajectory.**

---

## 7. Gate 1 — questions for the user

Before launching Phase 1, please confirm or redirect:

1. **Headline number choice for the executive summary** — should it be the operational "**8 files**" (A1f), the structural "**15 sources**" (A1e), or both as the headline pair? My recommendation: both, framed as "8 files ride on 15 latent sources."

2. **Is the duplicate `NT-V3/strategy_actor/shared/` directory genuinely orphan**, or is there a runtime path I missed where it gets imported (e.g. a `PYTHONPATH` override in the runner image)? If orphan, this likely becomes the audit's biggest single P0 deletion.

3. **Phase 1 scope confirmation** — proceed with all six specialist agents (A2 DB, A3 NUI, A4 Wiring, A5 Complexity, A6 Adversarial, +A7 Synthesis at end) in parallel? Or sequence them?

4. **Should `strategy_league/` and `research/s11b/core/` near-duplicates be in scope** for the Architecture audit, or are these explicitly research scratchpads we should annotate-and-skip?

Awaiting your call before Phase 1.
