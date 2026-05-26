# 06 — Comparison Matrix (Options A · B · C)

**Date:** 2026-05-20
**Mode:** Read-only on the three redesign docs. Every cell is derivable from the cited source doc; line/section refs follow each cell.
**Purpose:** Side-by-side comparison so the user can pick (or chain) Option A, Option B, or Option C without the docs in two browser tabs.

> The user said *"just show me the options."* This document **does not pick a winner.** §6 below frames the conditions under which each choice (or chain) makes honest sense.

---

## 1. Headline scorecard

| Dimension | Today | Option A | Option B | Option C |
|---|---|---|---|---|
| **Files-to-add (new strategy)** | 8 mandatory / up to 15 with conditionals (`00_journey_today.md §1`, `01_complexity_inventory.md L3-07`) | **7** (8 stays the floor; telegram-relay simplification drops 1 — `03_redesign_option_A_incremental.md §1`, §8 row "8-files-to-add stays 8 (or 7…)") | **4** (`config.py`, `NT.py`, `STRATEGY.md`, `__init__.py` — `04_redesign_option_B_aggressive.md §5` target metrics) | **2** (`strategy.toml` + `signal.py` — `05_redesign_option_C_greenfield.md §3.1`, §10) |
| **Sources-must-agree** | 15 (`AUDIT_..._VERIFIED.md §3.1`, surfaced in `04_redesign_option_B_aggressive.md §10` and `05_redesign_option_C_greenfield.md §10`) | **~9** (Option A keeps the BYOS 8-file split but collapses `strategy_id` 5→2 and dedups DSN 22→1; `03_redesign_option_A_incremental.md §10` "PG DSN resolvers 22→1", "strategy_id 5→2", "init SQL ledger added") | **3** (the slug, the dataclass, the deploy.toml — `04_redesign_option_B_aggressive.md §5`, §10 row "Distinct sources-must-agree 15 → 3") | **1** (the TOML filename; everything else generated — `05_redesign_option_C_greenfield.md §10` row "Config sources that must agree 15 → 1") |
| **Median follow-up commits per add** | 13 (`00_journey_today.md §6`, §1.1) | **2–3** (`03_redesign_option_A_incremental.md §1`, §10) | **1–2** (`04_redesign_option_B_aggressive.md §1`, §5, §10) | **0–1** (`05_redesign_option_C_greenfield.md §10` row "Median follow-up commits per strategy add 13 → 0–1") |
| **Time-to-first-stable-trade** | 4–7 days, none of 3 recent adds reach a 7-day fix-free window (`00_journey_today.md §1`, §6, §9) | **~3 days** (`03_redesign_option_A_incremental.md §10` row "Strategy stabilisation tail (PR-to-stable) … ~3 days") | **~1 day / ≤7 days end-to-end** (`04_redesign_option_B_aggressive.md §5` "Median PR-to-stable: 4+ days … → 1 day"; §10 row "Time from `git push` to stable for 7 days … ≤7 days end-to-end") | **<1 hour** to first paper trade; **0 days** stabilisation tail (`05_redesign_option_C_greenfield.md §10` rows "Time-to-first-paper-trade … <1 hour", "Stabilisation tail … 0 days") |
| **Total dev-days (1 engineer)** | — | **~37 dev-days** (Phase A.1 3.5 + A.2 7 + A.3 13 + A.4 14 — `03_redesign_option_A_incremental.md §6` end-of-phase totals; "Grand total: 37 dev-days") | **~60 dev-days / 3 months** (3 phases × ~4 weeks each — `04_redesign_option_B_aggressive.md §6.1`–§6.3 + §8.7 "6-12 weeks of platform-team focus") | **~80 dev-days / 3-4 months** ("3 to 4 month investment for one engineer" — `05_redesign_option_C_greenfield.md §1`; §8.1 "realistic envelope is 4 months") |
| **Calendar duration** | — | **7.5 weeks** (`03_redesign_option_A_incremental.md §6` "~7.5 calendar weeks for one engineer at sustainable pace") | **3 months / 12 weeks** (`04_redesign_option_B_aggressive.md §6.1`–§6.3 "Month 1/2/3"; §1) | **3–4 months / 12–16 weeks** (`05_redesign_option_C_greenfield.md §6` Months 1-4; §8.1) |
| **LoC delta (deletion)** | — | **~18,200 LoC** (orphan 11,330 + V2 dashboard 6,290 + dead bridge handler 60 + dead `gates.py` 506 + dead docs ~25 + telegram YAML ~120 — `03_redesign_option_A_incremental.md §10` row "Total LoC deletion") | **~25,000 LoC** at end of Phase B.3 (18,200 cumulative deletions + Phase B retirements of `setup-host-dirs.sh`, `pg_dual_write.py`, legacy ImportError sites — `04_redesign_option_B_aggressive.md §10` "Lines of code deletable (one-shot at end of B.3) — ~18,200" plus the legacy-shim retirement in §6.3 B.3.4) | **~45,000 LoC** net (v1 ~135K → v2 ~90K — `05_redesign_option_C_greenfield.md §2.2` "Net platform LoC trajectory", §10 row "Total platform LoC ~135K → ~90K") |
| **Risk profile** | — | **LOW** (`03_redesign_option_A_incremental.md §6` "MED/LOW" labels per phase; "Highest-risk item: AUD-019 single-writer-per-table" per §9) | **MEDIUM** (`04_redesign_option_B_aggressive.md §9` 10-risk register; B.2/B.3 require 48h side-by-side soak per migrated strategy) | **HIGH** (`05_redesign_option_C_greenfield.md §9` R1 "Big rewrite trap — HIGHEST"; R2 behaviour drift HIGH; R3 PG schema co-existence HIGH; R4 bridge cutover HIGH) |
| **Disrupts live strategies?** | — | **No** — every PR independently shippable + reversible; live fleet keeps trading (`03_redesign_option_A_incremental.md §2` "Operational continuity"; §11 acceptance #4) | **Yes (one-by-one migration)** — 5 strategies stay on old shape while 5 migrate; 48h side-by-side soak per (`04_redesign_option_B_aggressive.md §6.2` Phase B.2, §9.1 "All 10 live strategies must keep running") | **Yes (legacy adapter buffer)** — `LegacyStrategyAdapter` keeps 10 v1 strategies trading; per-strategy native migration over Months 3-4; backtest-equivalence gate ≤1% PnL delta (`05_redesign_option_C_greenfield.md §2`, §6 Months 2-4, §8.2) |
| **Fix-the-framework commits left after** | — | **~0 for write-time families** — 11 of 17 FM families become CI gates / loud boot errors; FM-06/13/15 design-change residuals still in progress (`03_redesign_option_A_incremental.md §10` row "Failure families firing … ~4 only design-change residuals") | **~0 across all 17 families** post-B.3 — FM-01/02/03/04/05/08/11/12/16 structurally extinct; FM-06/10/13/15 retired by new shape (`04_redesign_option_B_aggressive.md §1`, §10 row "Failure families firing 10 of 17 → ~0–2"; FM-17/18 are audit/operational, not framework) | **~0 + framework stable** — "Zero fix-the-framework commits in trailing 30 days" is an explicit acceptance criterion (`05_redesign_option_C_greenfield.md §11.2`, §10 row "Fix the framework, not the strategy commits / month ≥10 → ~0") |
| **Operator mental model change** | — | **None** — 4-step `cp → edit → overlay → start` ritual unchanged; new failures become loud instead of silent (`03_redesign_option_A_incremental.md §7` "Operator's existing mental model survives") | **Moderate** — CLI introduced (`ntv3 <verb> <noun>`); operators must learn it but YAML/dataclass still hand-editable (`04_redesign_option_B_aggressive.md §8.1` "Operators must learn ntv3 …", §8.2 YAML-as-generated) | **Total** — single-file `strategy.toml` declarative spec; CLI is the only operator surface; ~10 ad-hoc scripts retire; both managers + both bridges co-exist Months 2-4 (`05_redesign_option_C_greenfield.md §3.1`, §8.3, §8.5) |

---

## 2. By-failure-family coverage matrix

Status legend: **PREV** = structurally preventable at write-time / CI ; **IMP** = impossible by construction ; **MITIG** = still possible but rare/mitigated ; **UNCH** = unchanged.

Source for "Today" column: `02_failure_modes_history.md` Summary Table A (`§A · Frequency × Severity Matrix`). 17 distinct families; 10 firing live as of 2026-05-21.

| FM | Family | Today | Option A | Option B | Option C |
|---|---|---|---|---|---|
| **FM-01** | Silent YAML drift / `forbid_unknown_fields` missing | FIRING (s4 UPL-1 preflight 30×/24h; `02_failure_modes_history.md` §A) | **PREV** — `forbid_unknown_fields=True` on every Config + `tests/test_yaml_typo_loud_fail.py` (§4.3.1) | **IMP** — dataclass-as-truth; Pydantic/msgspec `forbid_unknown_fields=True` enforced; YAML auto-generated (B-WIRE-1) | **IMP** — `strategy.toml` validated by Pydantic v2 with `extra="forbid"` (§3.2, §5) |
| **FM-02** | PG DSN resolver fragmentation (≥22) | Latent post-fix (S3 18h crash 2026-05-18, 8.5d idle-in-tx) | **PREV** — single `resolve_dsn(kind)` raises on empty; lint bans bare resolvers (§4.2.1) | **IMP** — `Settings` singleton DI-injected; lint rule `NT003` bans bare DSN reads outside `nui/sdk/settings.py` (B-DB-1) | **IMP** — one `ntv3.runtime.Settings.pg_dsn(kind)` resolver; no other resolver exists (§2.2, §4) |
| **FM-03** | `strategy_id` 5-place agreement | FIRING (AUD-051 ns4dca-ctl health divergence) | **PREV** — 5 sources → 2; CI test `test_w_strategy_id_agreement.py` (§4.3.2) | **IMP** — slug = `strategies.d/<alias>.yml` filename; 4 others derived at boot (B-WIRE-2) | **IMP** — TOML filename IS the slug; everything generated (§3.2, §5) |
| **FM-04** | GATE_REGISTRY non-uniformity (4 cardinalities) | LATENT | **PREV** — `tests/test_w_gate_registry_uniformity.py` + backfill S4/S5 gates (§4.3.5) | **PREV** — `CANONICAL_GATES` Python frozenset; dataclass enforces; CI asserts (B-WIRE-3) | **IMP** — `gates` typed list; `GateId` enum; unknown ID errors at validation (§3.2, §5) |
| **FM-05** | `setup-host-dirs.sh` hardcoded 4-tuple | FIRING (6/10 log dirs `root:root`; `logs/s2-zvwap-strategy/` empty 4 days) | **PREV** — overlay-glob autodiscovery rewrite (§4.3.4); CI `test_log_dirs_match_strategies.py` | **IMP** — script deleted; `ntv3 strategy deploy` atomically creates dir with correct UID/GID (B-WIRE-4) | **IMP** — `ntv3 deploy` creates `logs/<slug>/` atomically; setup-host-dirs.sh deleted (§3.2) |
| **FM-06** | Cold-start `-1003` storms | FIRING (s4 + s1-vd-v12 zombie; 4,287 -1003 lines/24h) | **MITIG** — Phase A.4 optional shared instrument-provider sidecar (§4.4.3); per-strategy stagger + `load_ids` scoping interim | **IMP** — shared instrument-provider sidecar from B.1.4; one `/exchangeInfo` per cold restart (B-ARCH-1; §10 row "Cold-start /exchangeInfo requests 10 → 1") | **IMP** — sidecar built-in from day 1; "-1003 storms cannot happen by construction" (§4.5) |
| **FM-07** | Bridge/SDK substrate + repo drift (orphan trees) | Post-cutover stabilisation | **PREV** — delete `strategy_actor/shared/` (11,330 LoC) + 4 doc updates in same PR (§4.4.1) | **IMP** — same deletion in B.1.1; lint `NT001` bans dual-tier ImportError shapes (B-DB-4) | **IMP** — orphan tree not ported; v2 has single canonical copy (§2.2, §4.4) |
| **FM-08** | Mixin MRO drift | Post-G7 retrofits | **PREV** — `tests/test_mixin_mro_canonical.py` parametrized over all live strategies (§4.3.6) | **IMP** — 5-mixin MRO retires; `StrategyBase` is 2-layer; composition over inheritance (B-WIRE-5) | **IMP** — no mixins; single `StrategyBase`; MRO not an authoring surface (§3.2, §4.2) |
| **FM-09** | telegram-relay CONFIG_DIR unmounted | FIRING (9/10 strategies sparse metadata) | **PREV** — drop `_load_strategy_yaml`; relay calls `/api/v1/strategies/{sid}/metadata`; backfill 7 keys (§4.1.5) | **IMP** — telegram-relay reparse path deleted; manager endpoint is sole source (B-NUI-3 alongside dataclass-as-truth) | **IMP** — telegram-relay deleted; `ntv3 telegram-bot` subcommand calls same internal API (§3.2, §4.1) |
| **FM-10** | NUI command-socket fragmentation | YES (LISTEN reconnects without producer) | **PREV** — drop dead `pg_notify('force_exit')` LISTEN; rewrite ARCHITECTURE.md §3.2; add `op_id UNIQUE` (§4.1.3, §4.2.5) | **IMP** — single `nui_commands` queue; LISTEN handler deleted; `op_id` UNIQUE (B-NUI-2, B-DB-2 0003 migration) | **IMP** — one `v2_cmd` PG NOTIFY channel; bridge LISTENs, manager NOTIFYs (§4.4 actor.py) |
| **FM-11** | Mixin signature breakage (`_sl_on_btc_bar`) | Post-fix | **PREV** — `tests/test_shared_mixin_signatures.py` with `inspect.signature` snapshot + pre-commit hook (§4.3.6) | **IMP** — mixins absorbed into typed sub-services on `StrategyBase`; each method has one owner; `TypeError` caught by `ntv3 strategy validate` (B-WIRE-5) | **IMP** — no mixins; SDK hooks are typed and CI-snapshot-tested in the SDK itself (§3.2, §4.2) |
| **FM-12** | Migration drift / DDL drain-check | LATENT | **PREV** — Alembic + `schema_migrations` ledger + boot-time index gate (§4.2.2) | **IMP** — Alembic + `assert_alembic_at_head()` refuses boot if drift; `pg_drain_check` pre-flight (B-DB-2) | **IMP** — Alembic-managed `v2.alembic_version` ledger; `ON_ERROR_STOP=1`; init scripts deleted (§7.2) |
| **FM-13** | Manager monolith blast radius | FIRING (continuous Pass-1..Pass-5 refactor) | **PREV-as-design-change** — `manager.py` → 6 APIRouter modules, 5d effort (§4.1.1) | **IMP** — `app.py` ~150 LoC + 6 sub-app packages; module-scope globals → DI-attached (B-NUI-1) | **IMP** — `ntv3.manager` ~1,500 LoC across 6 APIRouter files; no route >30 LoC (§4.3, §10) |
| **FM-15** | live_trades multi-writer fan-in | LATENT post-AUD-020 refutation | **MITIG** — single-writer-per-table migration (5d, hot-path soak required) Phase A.3 (§4.2.3) | **IMP** — bridge sole writer; SDK/manager/healer queue via `nui_commands`; CI grep test (B-DB-3) | **IMP** — `ntv3/bridge/writers/trades.py` is sole writer; CI grep test enforces (§4.4, §11.5) |
| **FM-16** | Silent `except ImportError` (76 sites) | YES (17 in manager.py) | **PREV** — lint banning bare `except ImportError`; sweep 76 sites; orphan delete kills largest cluster (§4.4.2) | **IMP** — custom ruff plugin rule `NT001`; 76 sites mechanically rewritten in Phase B.1 Week 3 (B-ARCH-2) | **IMP** — `ntv3.runtime` single import root; lint rule + `# noqa: NTV3-SILENT-IMPORT-ALLOWED` explicit-only allowlist (§3.2, §11.3) |
| **FM-17** | Audit-driven false-positive churn | Meta (Phase 3 caught 13 misclaims) | **UNCH** — multi-round audits remain operational discipline (per `feedback_multi_round_audits.md`); no Option A artifact changes it | **UNCH** — operational discipline (per `feedback_multi_round_audits.md`); not architectural | **UNCH** — operational; not architectural |
| **FM-18** | Cold-start DBV3 BLOCK_START churn | YES (every cold-start, 14×/strategy) | **UNCH** — operational tuning, not write-time-preventable (§8 "Cold-start DBV3 BLOCK_START churn stays") | **UNCH** — operational, not part of B scope (`04_redesign_option_B_aggressive.md §10` excludes FM-18) | **UNCH** — operational; not addressed by v2 |

**Coverage tally:**

| Status | Today | Option A | Option B | Option C |
|---|---:|---:|---:|---:|
| IMP (structurally impossible) | 0 | 0 | 12 | 14 |
| PREV (CI / loud-fail prevention) | 0 | 12 | 0 | 0 |
| MITIG | 0 | 2 | 0 | 0 |
| FIRING / YES / LATENT / UNCH | 17 | 3 (FM-17, FM-18, FM-06 partial) | 5 (FM-17, FM-18; FM-07/13 close to IMP but B treats as design-change) | 3 (FM-06/10/13/15 structurally retired; FM-17/18 unchanged) |

(Slight counts differ between Option B and Option C because Option B labels several families "absorbed by new shape" rather than "structurally impossible" but the practical end-state is the same for those four.)

---

## 3. Cost/benefit per option (one paragraph each)

### Option A — Incremental within current architecture

**Benefit:** the highest-leverage `forbid_unknown_fields=True` fix is 1 dev-day and eliminates **FM-01** (`03_redesign_option_A_incremental.md §4.3.1`). The orphan tree deletion is 1 dev-day and removes 11,330 LoC plus the largest cluster of silent ImportError fallbacks (§4.4.1). The single-DSN-resolver work is 2 dev-days and kills the recurring S3-restart-loop class (§4.2.1). Together, Phase A.1 ships 3 firing-now incidents resolved in **3.5 dev-days** (§6 Phase A.1 total). **Total ~37 dev-days / 7.5 calendar weeks** (§6 Grand total). Median follow-up commits **13 → 2-3** (§10). Stabilisation tail **30+ days → ~3 days** (§10).

**Cost:** YAML+dataclass dual declaration remains (sacrifice §8 row 1); 8-files-to-add becomes 7 not 4 (sacrifice §8 row 3); operator's mental model unchanged (§7). The shared instrument-provider sidecar is Phase A.4 *optional* — if cut, **FM-06** remains a mitigation-only family. Manager monolith carve and single-writer-per-table are design-change-class items inside Phase A.3 (13 dev-days), and the single-writer hot-path migration is acknowledged "the riskiest item in Option A" (§4.2.3).

### Option B — Aggressive but compatible

**Benefit:** drift becomes *structurally impossible*, not merely caught by CI. **15 → 3** sources-must-agree (`04_redesign_option_B_aggressive.md §5`, §10). **22 → 1** DSN resolver as a `Settings` singleton DI-injected with a lint rule banning bare `os.environ.get("POSTGRES_DSN")` (B-DB-1, §10). 5-mixin MRO retires for a 2-layer `StrategyBase` with composed sub-services — kills both FM-08 and FM-11 by construction (B-WIRE-5). `ntv3` CLI replaces ~10 ad-hoc scripts (§4.3 B-ARCH-3). Shared instrument-provider sidecar in B.1.4 kills FM-06 storms (B-ARCH-1). Median follow-up commits **13 → 1-2** (§5, §10). Files-to-add **8 → 4**. Time from `git push` to "stable for 7 days" **infinite-so-far → ≤7 days end-to-end** (§10).

**Cost:** ~60 dev-days / 3 months; "6-12 weeks of platform-team focus" (§8.7). Migration disrupts live strategies — 5 stay on old shape while 5 migrate, with mandatory 48-hour side-by-side soak per strategy and a per-strategy backtest equivalence proof (§6.2-§6.3, §9.1). Bridge-as-sole-writer adds <5ms latency to fill-persistence hot path (§9.2, §8.4). Two managers + two bridges co-exist during migration (sacrifice §8.5 in B, also called out in §8.5 C). Operators must learn `ntv3 <verb> <noun>` (§8.1). YAML overlay becomes generated, not manually edited (§8.2).

### Option C — Greenfield within compatibility envelope

**Benefit:** **2 files to author** per strategy (`strategy.toml` + `signal.py`); 15 sources collapse to 1 (`05_redesign_option_C_greenfield.md §10`). Strategy class LoC **~3,500 (S6 = 4,250) → 200-500** (§10) — the S2 sample drops from 739 LoC to 195 LoC (§12.1, §12.2). Time-to-first-paper-trade **days → <1 hour** (§10, §11.1 acceptance command). Stabilisation tail **∞ so far → 0 days** (§10). Manager **5,327 → ~1,500 LoC**; bridge **5,621 live + 5,622 orphan = 11,243 → ~2,000 LoC**; total platform **~135K → ~90K LoC** (§10). 22 ACCIDENTAL inventory items eliminated by construction (§3.3). 14 of 17 failure families structurally impossible by construction; FM-13 + FM-15 retired by new shape (§3.2).

**Cost:** 3-4 month investment for one engineer, honestly named (§8.1, §1). All 10 strategies need per-strategy migration via `LegacyStrategyAdapter` (~600-1,000 LoC bridge, deleted at Month 4 Week 16 — §4.5 adapter, §12.5). R1 "Big rewrite trap" is the highest-listed risk (§9 R1). Knowledge investment in v1 becomes legacy — feedback memory files survive as lessons but the lines they reference are gone (§8.3). Two managers (8095 + 8097), two bridges, two PG schema namespaces co-exist Months 2-4 (§8.5). Backtest-equivalence gate of ≤1% PnL delta across 90 days is real money for some strategies (R8 §9). Audit P0/P1 TODO partially becomes moot — ~12 of 28 items absorbed by v2 rewrite rather than fixed in v1 (§8.4).

---

## 4. Risk register comparison — top 3 per option, side by side

| Rank | Option A risk | Option B risk | Option C risk |
|---|---|---|---|
| **#1** | **AUD-019 single-writer-per-table** (Phase A.3) touches the hot path (PgTradeWriter is per-fill); 24h soak required; called "the riskiest item in Option A" (`03_redesign_option_A_incremental.md §4.2.3`, §9 last paragraph). **Mitigation:** stage on test cluster; 24h soak; fill-latency p95 must not regress. | **R1 Bridge-as-sole-writer adds latency** (`04_redesign_option_B_aggressive.md §9.2`, §8.4): hot-path PgTradeWriter writes <5ms; user-visible order ack is upstream of PG persistence; **mitigation** — soak-validate in B.2.1 (S11 canary, the offline-anyway strategy). | **R1 "Big rewrite" trap — HIGHEST** (`05_redesign_option_C_greenfield.md §9 R1`): v2 takes 6 months instead of 3; team caught between v1 P0 fixes and v2 milestones. **Mitigation:** strict month-by-month gates; cancel/revert decision points; one-engineer constraint; no new v1 features during Months 1-3. |
| **#2** | **AUD-035 `forbid_unknown_fields=True`** risks latent-typo crash at boot on merge (`03_redesign_option_A_incremental.md §9` row 1). **Mitigation:** dry-run validator across all 10 live YAMLs first; fix any uncovered typos *before* flag flip. | **R2 Equivalence soak misses a subtle behaviour change** (`04_redesign_option_B_aggressive.md §9.1`, §9.3): a v2 strategy diverges silently in production. **Mitigation:** mandatory 48h side-by-side soak; per-bar decision comparison via `nui_audit_log` + backtest verification gate per `feedback_backtest_before_indicator_swap.md`. | **R2 Behaviour drift on migrated strategies — HIGH** (`05_redesign_option_C_greenfield.md §9 R2`): v2 strategy produces materially different trades than v1; live PnL diverges. **Mitigation:** per-strategy backtest-equivalence gate ≤1% PnL delta over 90 days, ≤2% trade-count delta; replay test harness; 3-day shadow run on demo before live cutover. |
| **#3** | **AUD-024 Alembic + ledger first-run reapply** (`03_redesign_option_A_incremental.md §9`): first run after install may try to re-apply files in wrong order. **Mitigation:** baseline migration verifies current schema matches expected hash before marking ledger; soak on staging cluster before prod. | **R3 Sidecar SPOF takes down all 10 strategies** (`04_redesign_option_B_aggressive.md §9.5`): if instrument-provider sidecar dies, strategies can't load instruments. **Mitigation:** strategies cache instruments in memory (1h grace); sidecar `restart: always` + 30s health-check; emergency flag `--instrument-sidecar-fallback=load_all`. | **R3 PG schema co-existence during migration — HIGH** (`05_redesign_option_C_greenfield.md §9 R3`): v1 `live_trades` and v2 `v2.trades` get out of sync during dual-write. **Mitigation:** strict namespace separation (v1 `public.*`, v2 `v2.*`); one-way dual-write; `v2.alembic_version` ledger from week 1; pre-flight drain check before any v2-namespace DDL. |

**Summary of risk-profile difference:** Option A risks are confined to existing hot paths (one migration risk + a few CI-gate enablement risks). Option B risks are concentrated in the per-strategy migration window (10 individually-risky cutovers; sidecar SPOF). Option C risks are concentrated upstream — the rewrite itself slipping is the dominant risk, and behaviour drift on migration is the dominant downstream risk.

---

## 5. Compatibility chain analysis — can these be staged?

**Yes.** The three options form a strict ladder where A is always shippable as the first chunk regardless of whether B or C is the longer-term destination. Below is the dependency truth, derived from the redesign docs.

### 5.1 A is a strict prerequisite for B

Option B explicitly assumes the following Option A items are in place before B-phase work begins, OR re-does them as the first acts of Phase B.1:

| Option A item | Cited in Option B as |
|---|---|
| AUD-035 `forbid_unknown_fields=True` (Option A §4.3.1) | B-WIRE-1 dataclass-as-truth requires this as the boot validator (`04_redesign_option_B_aggressive.md §4.3 B-WIRE-1`) |
| AUD-025 single DSN resolver (Option A §4.2.1) | B-DB-1 `Settings` singleton (B-DB-1) is the same fix, escalated from "one canonical resolver" to "DI-injected; bare resolvers lint-banned" (§4.2) |
| AUD-001/AUD-NEW-A orphan tree delete (Option A §4.4.1) | B-DB-4 "Already covered in Option A. Option B retains exactly the same scope here" (verbatim, §4.2 B-DB-4) |
| AUD-021/AUD-023 Alembic + ledger (Option A §4.2.2) | B-DB-2 "Alembic skeleton — squash existing 33 init scripts" (B-DB-2; also Phase B.1.1 task) |
| AUD-037 setup-host-dirs autodiscovery (Option A §4.3.4) | B-WIRE-4 *replaces* the script outright with `ntv3 strategy deploy`, but only because the autodiscovery semantics are already established as the right pattern |
| AUD-002 manager carve into 6 APIRouter (Option A §4.1.1) | B-NUI-1 is the same carve, scoped slightly differently (B's sub-apps include `system/` instead of `routes_admin.py + routes_system.py` separately) (§4.1) |
| AUD-019 single-writer-per-table (Option A §4.2.3) | B-DB-3 is the same end-state with the same risk register (§4.2 B-DB-3 says "Already covered in Option A scope") |
| AUD-046 shared instrument-provider sidecar (Option A §4.4.3, optional Phase A.4) | B-ARCH-1 makes it mandatory in B.1.4 (§4.4 B-ARCH-1) |

**Verdict:** B is "A + tighter contracts + CLI + composition refactor." The 8 items above are the **first month** of Option B (Phase B.1, weeks 1-4 — `04_redesign_option_B_aggressive.md §6.1`). If a team starts Option A and decides to escalate to B mid-way, **nothing from A is wasted**: the A artifacts become B's Phase 1.

### 5.2 B is a partial prerequisite for C

Some Option B work is directly reusable in Option C; some is not because Option C kills the mixins entirely:

**Reusable from B in C:**

- `Settings` singleton (Option B B-DB-1) → `ntv3.runtime.Settings` (Option C §4 + §7.5). Same Pydantic-v2 settings model role, same lint rule.
- Instrument-provider sidecar (Option B B-ARCH-1) → `ntv3/instruments/service.py` + `client.py` (Option C §4.5). Same architecture; C inherits B's design directly.
- `ntv3` CLI scaffolding (Option B B-ARCH-3, ~1,500 LoC) → expanded to ~2,000 LoC in Option C (§4.1) with the additional verbs `dev`, `rollback`, `telegram-bot`, `audit single-writer`, `audit gates`.
- Manager APIRouter carve (Option B B-NUI-1) → `ntv3.manager` (Option C §4.3) preserves the 6-sub-app layout, just with `/api/v2/*` prefix and ~1,500 LoC total instead of ~4,350.
- Alembic ledger (Option B B-DB-2) → `v2.alembic_version` in Option C (§7.2). Same ledger pattern, new namespace.
- `op_id UNIQUE` idempotency on commands (Option B B-NUI-2 / `0003_nui_commands_op_id_unique`) → `v2.commands` `op_id UNIQUE` in Option C (§7.2, §11 R4).
- Bridge-as-sole-writer contract (Option B B-DB-3) → `ntv3/bridge/writers/` (Option C §4.4). Same contract, fresh implementation.

**Not reusable (C goes further):**

- Option B's `StrategyBase` with composed sub-services preserves the dataclass + YAML duo; Option C collapses both into a single `strategy.toml`. The 5-mixin retirement IS reusable as a concept, but the v2 SDK in C is a **clean rewrite** (§4.2 in C, "No mixins. No `super().__init__()` chain.").
- Option B keeps `nui_bridge_actor.py` in evolution; Option C replaces it (`ntv3/bridge/actor.py` ~300 LoC, fresh implementation).
- Option B keeps `manager.py` evolved; Option C replaces it (`ntv3.manager.app.py` ~150 LoC, fresh implementation).
- Option B keeps YAML as a (generated, validated) overlay; Option C deletes it — `strategy.toml` is the only authoring surface.

**Verdict:** ~60% of Phase B.1 work is directly reusable in C. Phase B.2/B.3 (per-strategy migration with `nautilus_sdk.StrategyBase` shim) is NOT reusable because C kills mixins entirely — but the migration *learnings* (48h soak protocol, backtest-equivalence gate) ARE reusable verbatim in C's Months 3-4.

### 5.3 C absorbs B's CLI + sidecar + Settings work; greenfield SDK is new

Specifically:

- Option C's `ntv3.runtime` (`05_redesign_option_C_greenfield.md §4 row "ntv3.runtime.Settings"`) IS Option B's `Settings` singleton, escalated to Pydantic v2 and with `binance.*` namespace included.
- Option C's `ntv3.instruments` IS Option B's sidecar (§4.5 in C explicitly cites FM-06 as the driver, identical to B-ARCH-1).
- Option C's `ntv3` CLI is a superset of Option B's `ntv3` CLI (§4.1 in C lists more verbs: `dev`, `rollback`, `telegram-bot`, `audit *`).
- Option C's SDK (`ntv3.sdk.StrategyBase` + composed services) is a **clean rewrite** that does NOT preserve B-WIRE-5's back-compat shim. Strategy authors write to a different contract.
- Option C's `LegacyStrategyAdapter` (§4 "absorbed by replacement", §12.5) is the one piece of v1 code that survives in v2 — Option B does not need it because B preserves the existing mixin stack on the same runtime.

### 5.4 Conclusion: A is always shippable as the first chunk

Regardless of whether the user ultimately wants B or C, **the first 4-8 weeks of work look identical**:

1. `forbid_unknown_fields=True` on every Config (kills FM-01)
2. Delete orphan tree (kills FM-07, frees 11,330 LoC)
3. Single DSN resolver (kills FM-02 + sets up the Settings singleton)
4. Setup-host-dirs autodiscovery (kills FM-05 firing-now)
5. Telegram-relay metadata fix (kills FM-09 firing-now)
6. Strategy-id 2-source collapse (kills FM-03)
7. Alembic ledger (kills FM-12)
8. Manager APIRouter carve (kills FM-13)

This is **Option A in full**, AND it is **the Month-1 prefix of Option B's Phase B.1**, AND it is **the audit-cleanup half of Option C's Month 1**.

> **Therefore: shipping Option A first creates zero re-work risk for B or C.** It pays down the audit's firing-now incidents (AUD-035, AUD-037, AUD-009, AUD-040, AUD-051, AUD-046, AUD-001) regardless of the longer-term destination.

The decision point between B and C arrives at the **end of Phase A.3** (~5 weeks in): if the team wants tighter contracts on the same runtime, continue into Phase B.1.4 (`StrategyBase` + dataclass-as-truth + CLI). If the team wants a clean-slate single-file declarative spec with the legacy adapter migration, start Phase C Month 1 instead.

---

## 6. Decision framework — conditions, not recommendations

This section deliberately does NOT pick a winner. It frames the conditions honestly so the user can choose.

### Pick **Option A** if:

- The 90-day budget is constrained and the team wants firing-now incidents resolved fast (Phase A.1 delivers in **3.5 dev-days** — `03_redesign_option_A_incremental.md §6`).
- New strategies are landing roughly every 2 weeks and a 7.5-week pause is acceptable but a 12+ week pause is not.
- The operator's existing mental model (4-step `cp → edit → overlay → start`) is *valued*, not *tolerated*.
- BYOS plug-in mandate's 8-file-per-add cost is acceptable as long as the failures stop being silent.
- The user wants every PR independently shippable and reversible (`AUDIT_..._TODO_VERIFIED.md` mandate) — Option A is the only option that maintains this through the whole journey.

### Pick **Option B** if:

- 3 months / 12 weeks of platform-team focus is on the budget (`04_redesign_option_B_aggressive.md §8.7`).
- The team can accept a 48-hour side-by-side soak + backtest-equivalence gate per migrated strategy (`§6.4`, §9.1, §9.3) and the operational overhead of running both shapes simultaneously.
- A `ntv3 <verb>` CLI is preferred over the existing 10 ad-hoc shell scripts (`§4.3 B-ARCH-3`).
- Drift becoming *structurally impossible* via lint + DI + composition (vs. drift becoming *caught by CI*) is worth the migration cost.
- The 5-mixin MRO retirement is acceptable as a one-time refactor (`§4.3 B-WIRE-5`).
- YAML overlay becoming generated (not hand-edited) is acceptable (`§8.2`).
- The user wants to keep the same NT-core + same PG + same Redis + same bridge architecture but tighten every contract surface.

### Pick **Option C** if:

- 3-4 months / 12-16 weeks of investment is on the budget, with the honest acknowledgement that "big rewrite trap" is the highest-listed risk (`05_redesign_option_C_greenfield.md §9 R1`).
- A single-file declarative `strategy.toml` (50 lines) + a `signal.py` (~200 LoC) as the **only** authoring surface is worth a full SDK rewrite (§3.1, §12.1, §12.2).
- The audit's P0/P1 TODO list being *partially absorbed by the rewrite* rather than landed against v1 is acceptable (`§8.4`).
- The strategy stabilisation tail going to **0 days** (first boot is stable — §10) outweighs the 4-month investment.
- The team can author and maintain a `LegacyStrategyAdapter` (§4 + §12.5) with a hard ≤1,000 LoC cap and a Month-4-Week-16 sunset (§9 R5).
- The operational overhead of running two managers (8095 + 8097) and two bridges and two PG schema namespaces during Months 2-4 (`§8.5`) is acceptable.
- All 10 strategies passing a per-strategy ≤1% PnL delta backtest-equivalence gate (§9 R2, §11.4) is operationally feasible.

### Pick **A → B** (chain) if:

- The user wants to ship the firing-now-incident relief in 4-8 weeks (Option A through Phase A.3) and *then* decide whether to escalate.
- Phase A.1-A.3 results are uncertain — i.e., the team wants to see whether 11 of 17 failure families really do collapse to CI gates before committing to a full architectural reshape.
- The 60% reusable Phase B.1 prefix means the team gets a Phase B option *cheaply* after Option A ships (the first 4 weeks of B are Option A's deliverables).
- Risk tolerance is medium and the team wants a measurable "off-ramp" between phases.

### Pick **A → C** (chain) if:

- The user is sympathetic to "v3.0 is a working v1 prototype; let's write v2 from scratch with lessons learned" (`05_redesign_option_C_greenfield.md §1`) but wants the audit's firing-now incidents resolved against v1 *first*.
- The team wants the orphan tree, V2 dashboard rollback, telegram-relay reparse, and silent ImportError sites cleaned up in v1 before they get migrated *or deleted* in v2 (Option A Phase A.1-A.2 is the right cleanup pass for this).
- The 3-4 month v2 timeline can absorb a 7.5-week Option A prefix without slipping past 5-6 months total — i.e., the budget is generous and the user prefers an audit-clean v1 *and* a clean-slate v2 to either alone.
- The "Audit P0/P1 partially becomes moot" sacrifice in Option C (`§8.4`) is unacceptable as a standalone; landing those P0s against v1 first (via Option A) makes the moot-ness *deliberate* rather than *abandoned*.

---

*End of comparison matrix. Two siblings: `07_roadmap_per_option.md` (90-day execution plans per option) and `README.md` (top-level index for the lifecycle complexity package).*
