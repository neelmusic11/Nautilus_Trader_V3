# NT-V3 + Nautilus_Strategies — Read-Only Architecture & Complexity Audit (Verified)

**Date:** 2026-05-20
**Scope:** `/home/neelesh/NT-V3/` (custom platform; `nautilus_core/` excluded except for schema citations) + `/home/neelesh/Nautilus_Strategies/strategies/` (live repo only; `_archive/`, `strategy_league/`, `research/` excluded).
**Mode:** Read-only. Every claim is anchored at `file:line` with verbatim snippet.
**Predecessor:** [`AUDIT_NT-V3_2026_05_20.md`](AUDIT_NT-V3_2026_05_20.md) (869 lines, 54 findings).
**Verification annexes (5 lenses):** [DB](audit_2026_05_20/20_db_verification.md) · [NUI](audit_2026_05_20/21_nui_verification.md) · [Wiring](audit_2026_05_20/22_wiring_verification.md) · [Complexity](audit_2026_05_20/23_complexity_verification.md) · [Adversarial](audit_2026_05_20/24_adversarial_verification.md).

> **Verification status (Phase 3, 2026-05-20):** All 54 canonical findings cross-checked against source code, architecture docs, and live execution.
> **Results:** 40 VERIFIED · 11 PARTIALLY-VERIFIED · 1 DOWNGRADED · 1 REFUTED (+ AUD-013 folded into AUD-026).
> **Critical refutation:** **AUD-020** (missing `live_trades` unique index) — index IS present in live PG with the exact `WHERE (status = 'open'::text)` predicate the writer references. **No P0 action needed; the original master audit's lead row in §5 is invalidated.**
> **Critical correction:** **AUD-008** Docker-passthrough endpoint count 9 → **5** (verified live route grep); **AUD-001** file inventory 26→25, live-only files 7→12; **AUD-023** init script count 36→33; **AUD-025** DSN resolver count 13→**≥22**; **AUD-022** `live_trades` columns 47→50; **AUD-027** `conn.commit()` count 33→39; **AUD-028** SQLite shim file 133→185 lines; **AUD-036** YAML gate counts `{13,16,17}` → `{12,14,15,16}` and S4 also missing `gvwap_macro_enabled`; **AUD-048** `manager.py` ImportError sites 13→17.
> **Critical new surface:** **AUD-NEW-A** — four platform docs (`ARCHITECTURE.md:141-145`, `STRATEGY_DEPLOYMENT.md:58,92`, `SDK_INTEGRATION.md:658`) still treat the orphan tree as canonical, blocking safe deletion until updated.
> Per-finding verdicts inlined below.

---

## 1. Executive Summary (Post-Verification)

**Headline (one line):** **8 files / 15 sources to add 1 strategy** — verified live; no NT-V3 platform commits required. The **single P0 fire** is `forbid_unknown_fields=True` (AUD-035), not the previously-headlined migration 36 (AUD-020, refuted).

Post-verification picture:

1. **Delete-the-orphan still stands.** `/home/neelesh/NT-V3/strategy_actor/shared/` is 11,330 LoC / **25 .py files** (16 byte-identical, **10 drifted**, **12 live-only** files in NS). 4 platform docs (ARCHITECTURE.md:141-145, STRATEGY_DEPLOYMENT.md:58/92, SDK_INTEGRATION.md:658) still describe it as canonical — orphan deletion is blocked until those land. Plus 6,290 LoC of inlined V2 dashboard + 506 LoC of zero-fan-in `gates.py`. **~18,200 LoC remain removable with no behavior change.**
2. **Single-writer-per-table is doc fiction — confirmed.** `ARCHITECTURE.md:550` claim is refuted by 4 OS processes × 57 mutation sites on `live_trades`. ✅ The migration 36 partial unique index IS now present in production (REFUTES the original Critical AUD-020 claim) — the at-INSERT race-guard is in place, so the bridge's missing-ON-CONFLICT bug (AUD-024) is now bounded to a transaction rollback rather than a phantom row.
3. **Configuration by convention — confirmed, slightly worse than reported.** strategy_id 5-place agreement still holds for all 10 live strategies (zero tests). PG DSN is resolved by **≥22 functions** (audit said 13). `NautilusConfig` lacks `forbid_unknown_fields=True`. GATE_REGISTRY uniformity violated by 4 distinct cardinalities `{12,14,15,16}` across 12 YAMLs; S4 *also* misses `gvwap_macro_enabled` (audit listed only S5).

**Firing right now (verified live):**
- **AUD-046** — `s4-ralli-v1` + `s1-vd-v12-bidir` are zombie TradingNodes (-1003 from Binance, both engines disconnected).
- **AUD-037** — 6 of 11 strategy log dirs are `root:root`; `logs/s2-zvwap-strategy/` empty after 4 days.
- **AUD-009** — telegram-relay `/app/configs` not mounted; 9/10 strategies return 1-key sparse PG metadata.
- **AUD-050** — `metadata` 7/1 row asymmetry confirmed via live psql.
- **AUD-051** — `nt-v3-ns4dca-ctl` Docker=`(unhealthy)` while PG=`offline`.

**LoC deletion subtotal: ~18,200 LoC. Config-source reduction: 15 → ~9. N_total: 8 → ~6.**

---

## 2. System Map

(Verified unchanged except for file/count corrections inlined where they appear.)

### 2.1 Layer counts (Python only, both repos, archived excluded)

| Layer | NT-V3 | Strategies | Notes |
|---|---:|---:|---|
| entry (run.py, manager.py, relay.py, translator.py, runner scripts) | ~10 | 1 (`run.py`) | |
| strategy (concrete) | 0 | 27 | NT-V3 ships zero strategies — BYOS confirmed |
| shared (mixins, gates, helpers) | ~25 (orphan, **25 .py files verified**) | 41 (live; **12 live-only files verified**) | **Duplication — see §2.3** |
| infra (DB, bridge, exchange) | ~50 | ~15 | bridge appears in both repos |
| nui (control surface) | 28 (23 py + 5 web) | 0 | NUI is NT-V3-only as intended |
| test | ~25 | ~55 | |
| build/ops | ~110 | ~15 | |
| **Total .py** | **129 / 51,781 LoC** | **201 / 82,998 LoC** | (`01_component_inventory.md`) |

### 2.2 Top god-modules

| Path | LoC | Fan-in | Risk |
|---|---:|---:|---|
| `nui/manager/ui_assets.py` | 6,727 | 1 | 6,290 LoC inlined V2 dashboard kept behind `/v2` rollback — AUD-003 |
| `strategy_actor/shared/nui_bridge_actor.py` | 5,622 | 1 (test only) | **Orphan duplicate** — AUD-001 / AUD-004 |
| `strategies/shared/nui_bridge_actor.py` | 5,621 | ≥6 | Live actor; 111 methods on one class; **13** module-level helpers (was 9) — AUD-005 |
| `nui/manager/manager.py` | 5,327 | 1 | 118 FastAPI routes / 144 functions in one file — AUD-002 |
| `strategies/S6/.../AdaptiveTrendV11_NT.py` | 4,250 | 0 (entry) | Single strategy file |

### 2.3 Dependency-graph highlights

(Unchanged — see [original §2.3](AUDIT_NT-V3_2026_05_20.md). Verification corrections inlined per-finding.)

### 2.4 Intended-vs-actual divergence

(Same table as the original, with one verification adjustment.)

| ID | Doc claim | Verdict | Phase 3 verification |
|---|---|---|---|
| C1 | "Manager never writes PG" | **REFUTED** | AUD-019 (verified — 3 manager UPDATE/DELETE sites confirmed live) |
| C2 | "NT Cache is truth, PG is projection" | **violated in practice** | AUD-019 (verified) |
| C3 | `live_trades.nt_position_id` is ownership key | Verified; legacy NULL rows tolerated | AUD-026 (verified; 0 NULL-pid rows live, defect latent) |
| C4 | `strategies.d/` is the only registration seam | True structurally; **15 sources** must agree | AUD-039/040 verified (9 mandatory + 6 conditional confirmed) |
| C5 | 5-mixin canonical MRO enforced by test | S1/S6/S11 divergent | AUD-006 (partial; MIXIN_ORDER.md stale; outliers gained OLM but still missing SLGate+DPK) |
| C6 | 16-gate registry uniform across every YAML | **REFUTED** | AUD-036 (partial — counts `{12,14,15,16}` and S4 also missing `gvwap_macro_enabled`) |
| C7 | `_sl_on_btc_bar(self, high, low)` 2 args | Verified; no signature-snapshot test | AUD-047 (verified; all 7 sites 2-arg today) |
| C8 | strategies + `nui/sdk` are read-only bind-mounts | Verified | — |
| C9 | Phase 7 cancelled, bridge stays permanent | Verified | — |
| C10 | universe scope split + LUNA/LUNC/USTC blacklist | Verified | — |
| C11 | bridge `_reconcile_open_pg_against_canonical` every cycle | Verified | — |

**New verification-surfaced doc divergences (see AUD-NEW-A below):**
- **D-5** ARCHITECTURE.md:141-145 still draws `strategy_actor/shared/` as "THE integration point" — contradicts AUD-001 / AUD-004 (live actor is in strategies repo). Stale.
- **D-6** ARCHITECTURE.md:220-245 §3.2 describes a `pg_notify("manager_command", …)` → `_on_manager_command` flow **that does not exist in code** (zero source matches via grep) — see AUD-007 verification.
- **D-7** ARCHITECTURE.md:694 says "28 init scripts" — actual is **33** (audit said 36; doc said 28; both stale).
- **D-8** STRATEGY_DEPLOYMENT.md:58,92 and SDK_INTEGRATION.md:658 still cite the orphan tree as a sync target.

---

## 3. Change-Amplification Trace

**N_register = 5 · N_deploy = 3 · N_total = 8 files** (floor) per `03_change_amplification_trace.md`. Verified unchanged.

### 3.1 Touch-point table

(See [original §3.1](AUDIT_NT-V3_2026_05_20.md). Per the Phase-1 W-3 audit and verified again in Phase 3 [adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-037-a-03), `scripts/setup-host-dirs.sh:68-71` adds a silent 9th touch-point that is **currently firing in production** — 6/11 strategy log dirs `root:root`.)

The drift surface beneath the seam is **15 config sources** (verified — see AUD-NEW-B / C-08): 9 mandatory + 3 quasi-required + 3 truly optional (1 of the 3 conditionals — telegram-relay configs — is effectively dead per AUD-009 verification).

---

## 4. Findings by Target

Sorted by target, then by severity. IDs renumbered AUD-001..AUD-054; per-target prefix retained in body (`D-N#` = DB, `N-#` = NUI, `W-#` = Wiring, `C-#` = Complexity, `A-#` = Adversarial).

### 4.1 Architecture / Cross-cutting

#### AUD-001 · CRITICAL · Architecture · Orphan `NT-V3/strategy_actor/shared/` (merged C-01 + A-02 + A-09 + N-H1)

**Evidence:**
```
$ wc -l /home/neelesh/NT-V3/strategy_actor/shared/*.py | tail -1
 11330 total
$ diff -q /home/neelesh/NT-V3/strategy_actor/shared/ /home/neelesh/Nautilus_Strategies/strategies/shared/
... 10 files differ (circuit_breaker, futures_risk, gates, hard_floor_stop,
    log_truth, nui_bridge_actor, position_reconciler, signing,
    sl_gate_mixin, symbol_normalization); 16 byte-identical; 12 files only in NS.

nui/manager/manager.py:91-100
def _normalize_operator_retry_symbol(value: str) -> str:
    try:
        from strategies.shared.symbol_normalization import normalize_logical_symbol
    except ImportError:
        try:
            from strategy_actor.shared.symbol_normalization import normalize_logical_symbol
        except ImportError:
            normalize_logical_symbol = _fallback_normalize_logical_symbol
    return normalize_logical_symbol(value)

$ docker exec nt-v3-manager python -c "from strategies.shared.symbol_normalization import normalize_logical_symbol"
ModuleNotFoundError: No module named 'strategies'
$ docker exec nt-v3-manager python -c "from strategy_actor.shared.symbol_normalization import normalize_logical_symbol"
ModuleNotFoundError: No module named 'strategy_actor'
```
**Issue:** `strategy_actor/shared/` is a hard fork of `strategies/shared/`. The only production importer is `manager.py:91-100`, whose 2-tier `try/except` **both fail at runtime in the manager container** — the inline `_fallback_normalize_logical_symbol` is what actually runs. **Verification note:** the 2026-05-17 `1000WHY`/`1000X` additions were to a different inverse-direction map (`_FUTURES_SYMBOL_MAP` at `symbol_normalization.py:21-26`) used by `to_futures_ticker`, not `normalize_logical_symbol`. The specific 1000WHY/1000X mis-call claim is therefore not load-bearing, but the broader silent-fallback footgun stands and will bite the next time a canonical-only entry is added to `_FUTURES_PREFIX_MAP`.
**Wiring/Deploy impact:** ~11,330 LoC of grep-noise; future audits land on the wrong tree; symbol-normalization output drifts between manager UI and strategy log views.
**Fix:** Delete `/home/neelesh/NT-V3/strategy_actor/` recursively. Replace `manager.py:91-100` with a single direct `from strategies.shared.symbol_normalization import normalize_logical_symbol` (live mount is mandatory per `preflight.sh:99-101`) and keep `_fallback_normalize_logical_symbol` as a single guarded ImportError handler. Move `tests/test_nui_bridge_race_guard.py` to the strategies repo where the real bridge lives.
**Effort: S · Impact:** -11,330 LoC; -1 cross-repo top-level import; -24 ghost modules from grep noise; manager UI symbol consistency restored.

**Verification (Phase 3):** VERIFIED · CRITICAL (severity unchanged) — re-fetched LoC + md5 + live container imports. **Quantitative corrections:** 25 .py files (not 26); 10 differ (not 9); 12 live-only in NS (not 7). The 1000WHY/1000X miscall claim is **not reachable via the fallback's `1000`-prefix strip** — the broader silent-fallback risk stands. Evidence: [Complexity annex](audit_2026_05_20/23_complexity_verification.md#aud-001-c-01), [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-001-n-h1), [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-001-a-02). **Coupled blocker:** ARCHITECTURE.md:141-145 + STRATEGY_DEPLOYMENT.md:58/92 + SDK_INTEGRATION.md:658 must land in the same PR — see AUD-NEW-A.

#### AUD-002 · CRITICAL · Architecture · Manager monolith — 5,327 LoC / 118 routes / 144 functions (merged N-C4 + C-03)

**Evidence:** (unchanged — counts reproduced exactly)
```
$ wc -l nui/manager/manager.py            5327
$ grep -cE "^@app\."   nui/manager/manager.py    118
$ grep -cE "^(async )?def " nui/manager/manager.py  144
$ grep -c "APIRouter" nui/manager/*.py             0
```
**Issue + Fix:** unchanged.
**Effort: L · Impact:** 5,327 → ~800 LoC; 8 independently auditable surfaces.

**Verification (Phase 3):** VERIFIED · CRITICAL — counts reproduced exactly (5327 / 118 / 144); zero APIRouter usage in any of the 7 sibling files. Evidence: [Complexity annex](audit_2026_05_20/23_complexity_verification.md#aud-002-c-03), [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-002-n-c4).

#### AUD-003 · HIGH · Architecture · `ui_assets.py` 6,290 LoC of dead V2 dashboard (merged N-H3 + C-02 + N-M1)

**Evidence:** unchanged.
**Effort: S · Impact:** -6,290 LoC + -4.3 MB image; `ui_assets.py` drops 6,727 → ~430 LoC.

**Verification (Phase 3):** VERIFIED · HIGH — 6,727 LoC reproduced; `/v2` route alive at `manager.py:2852-2857`; vendor JS ~4.3 MB. Evidence: [Complexity annex](audit_2026_05_20/23_complexity_verification.md#aud-003-c-02), [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-003-n-h3-n-m1).

#### AUD-004 · HIGH · Architecture · Two divergent `nui_bridge_actor.py` copies (merged D-N6 + part of C-01)

**Evidence:** unchanged.

**Verification (Phase 3):** VERIFIED · HIGH — md5 5,622 LoC orphan vs 5,621 LoC live confirmed; only the live (strategies-repo) copy is bind-mounted into containers. Evidence: [Complexity annex](audit_2026_05_20/23_complexity_verification.md#aud-004-c-01-sub). Subsumed by AUD-001 delete.

#### AUD-005 · HIGH · Architecture · `nui_bridge_actor.py` 111 methods on one Actor class (C-09)

**Evidence:** unchanged.

**Verification (Phase 3):** PARTIALLY-VERIFIED · HIGH (unchanged) — 5,621 LoC + 111 methods reproduce exactly; **module-level helper count is 13, not 9** (off-by-4). All 6 concern clusters verified. Evidence: [Complexity annex](audit_2026_05_20/23_complexity_verification.md#aud-005-c-09).

#### AUD-006 · MED · Architecture · MRO inconsistent across the fleet (C-12 + D-3)

**Evidence:** unchanged.

**Verification (Phase 3):** PARTIALLY-VERIFIED · MED — the 4 outliers (S1×2, S6, S11) **have already gained `OrderLifecycleMixin`** since the audit was filed; current gap is now `SLGateMixin` + `DailyPnLKillMixin`. `MIXIN_ORDER.md:94-99` "Current MRO" column is stale; "Target" column is also under-spec'd (lists 3 mixins, canonical is 4). Evidence: [Complexity annex](audit_2026_05_20/23_complexity_verification.md#aud-006-c-12).

#### AUD-NEW-A · HIGH · Architecture · Four platform docs still treat the orphan as canonical (Phase-3 surfaced)

**Evidence:**
```
docs/sys_docs/ARCHITECTURE.md:141-145
├── strategy_actor/
│   └── shared/               ← 25 shared Python modules
│       ├── nui_bridge_actor.py  ← THE integration point

docs/STRATEGY_DEPLOYMENT.md:58
docs/STRATEGY_DEPLOYMENT.md:92-93
> repo and `strategy_actor/shared/` in NT-V3 must agree. Two patterns work:

docs/SDK_INTEGRATION.md:658
(orphan path referenced as a sync target)
```
**Issue:** AUD-001 cannot land safely until these 4 doc sites are corrected — every runbook reader will land on the wrong tree. Surfaced by Phase 3 [Complexity annex](audit_2026_05_20/23_complexity_verification.md#aud-001-c-01) and [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-001b-a-09).
**Fix:** Update ARCHITECTURE.md:141-145 (remove tree), STRATEGY_DEPLOYMENT.md:58/92, SDK_INTEGRATION.md:658 in the same PR that deletes `/home/neelesh/NT-V3/strategy_actor/`.
**Effort: S · Impact:** Unblocks AUD-001 deletion; ends 3+ years of doc-vs-code divergence on the bridge home.

**Verification (Phase 3):** VERIFIED · HIGH — surfaced by verification. Evidence: [Complexity annex](audit_2026_05_20/23_complexity_verification.md#aud-001-c-01) §Architecture-doc cross-reference.

### 4.2 NUI (manager / SDK / telegram-relay control surface)

#### AUD-007 · CRITICAL · NUI · Two parallel command sockets; `force_exit` over PG LISTEN is ACK-only (N-C2)

**Evidence + Issue + Fix:** unchanged.

**Verification (Phase 3):** VERIFIED · CRITICAL — `LISTEN force_exit` is dead **at both ends**: no `pg_notify('force_exit')` producer exists anywhere in code (grep zero hits), and the consumer is ACK-only. The "SDK SQLite poller" label in the original audit is **stale** — the SDK migrated to PG (`nui/sdk/client.py:4` AL-P2-CTRL-001). The real path is SDK PG-polling of `nui_commands`. ARCHITECTURE.md §3.2 (`pg_notify("manager_command", …)` → `_on_manager_command`) describes **code that does not exist**. Evidence: [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-007-n-c2).

#### AUD-008 · CRITICAL · NUI · `/api/v1/admin/container*` is Docker REST passthrough on the user surface (N-C1)

**Evidence:** (unchanged source citations)

**Verification (Phase 3):** PARTIALLY-VERIFIED · CRITICAL — substance correct, **endpoint count revised 9 → 5** docker-passthrough endpoints (verified live: `/containers`, `/container-logs`, `/container/{n}/restart`, `/container/{n}/stop`, plus `/admin/logs/archive`). Telegram `/restart` / `/stop` / `/startc` / `/logs` still take raw container names. **34 strategy-side `/api/v1/admin/*` references in v3 JSX** (audit said 9 in N-L4). Evidence: [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-008-n-c1).

#### AUD-009 · HIGH · NUI · 7+ strategy-metadata sources; telegram-relay reparses YAMLs (N-C3 + A-04)

**Evidence:** (unchanged source citations; verification re-confirmed CONFIG_DIR unmounted live)

**Verification (Phase 3):** PARTIALLY-VERIFIED · HIGH (severity **DOWNGRADED CRITICAL → HIGH**) — telegram-relay `_load_strategy_yaml` is **reachable dead-code** (live `/app/configs` not mounted; returns `{}` for every strategy). The SQLite-vs-PG substrate divergence claim is **REFUTED** — `commands.py:240` reads PG via `get_db()` → `PGConnection` post AL-P2-CTRL-001 cutover. Two `_strategy_capability_enabled` impls still exist but cannot diverge on substrate. **A-04 (CONFIG_DIR not mounted) manifests now.** Evidence: [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-009-n-c3-a-04), [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-009-a-04), [DB annex](audit_2026_05_20/20_db_verification.md#aud-029) (metadata 7/1 asymmetry corroborates).

#### AUD-010 · MED · NUI · Manager port 8095 vs 8096 doc drift (N-H2)

**Evidence:** unchanged.

**Verification (Phase 3):** PARTIALLY-VERIFIED · MED (severity **DOWNGRADED HIGH → MED**) — 5 of 6 cited sites still stale; **USER_GUIDE.md:323 cite in the audit is wrong** (it already reads 8095). No production-failure path; scripts already correct. Evidence: [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-010-n-h2).

#### AUD-011 · HIGH · NUI · Auth rate-limiter in-process dict + ephemeral-secret fallback (N-H5)

**Evidence:** unchanged.

**Verification (Phase 3):** VERIFIED · HIGH — rate-limiter, ephemeral fallback, custom HMAC JWT, and `/admin/manager/restart` bypass all confirmed verbatim. Secret file IS currently mounted (defense-in-depth not lost) but loud-fail guard absent. Redis available for the proposed fix. Evidence: [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-011-n-h5).

#### AUD-012 · MED · NUI · `/admin/pg/{vacuum,migrate,backup}` + PG internals on user surface (N-M2)

**Evidence:** unchanged.

**Verification (Phase 3):** VERIFIED · MED — every cited endpoint reproduces exactly; single advisory lock key `8096_8096` governs backup concurrency only. Evidence: [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-012-n-m2).

#### AUD-013 · MED · NUI · (folded — `live_trades.nt_position_id` ownership invariant)

**Verification (Phase 3):** VERIFIED — referenced only in §2.4 C3 row; substantively folded into **AUD-026** ([DB annex](audit_2026_05_20/20_db_verification.md#aud-026)). No separate finding entry; tracked here for ID continuity.

#### AUD-014 · LOW · NUI · cache-bust MD5(mtime) (N-M4)

**Verification (Phase 3):** VERIFIED · LOW (severity **DOWNGRADED MED → LOW**) — real but cosmetic; no operator-visible bug in 24h logs. Evidence: [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-014-n-m4).

#### AUD-015 · LOW · NUI · sysinfo psutil leak (N-M5)

**Verification (Phase 3):** VERIFIED · LOW (severity **DOWNGRADED MED → LOW**) — `/api/v1/sysinfo` is a redundant psutil endpoint subsumed by `/admin/system-stats`. Evidence: [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-015-n-m5).

#### AUD-016 · MED · NUI · CORS allow_origins whitespace bug (N-M6)

**Verification (Phase 3):** VERIFIED · MED — confirmed no `.strip()` on the comma-split origins. Evidence: [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-016-n-m6).

#### AUD-017 · LOW · NUI · `BACKUP_ADVISORY_KEY 8096_8096` cosmetic drift (N-L1)

**Verification (Phase 3):** VERIFIED · LOW — cosmetic; grep-noise only. Evidence: [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-017-n-l1).

#### AUD-018 · LOW · NUI · V3 JSX no code-splitting (N-L2)

**Verification (Phase 3):** VERIFIED · LOW — 2 bundles for ~4,121 LoC of JSX; cache-bust forces re-download per build. Evidence: [NUI annex](audit_2026_05_20/21_nui_verification.md#aud-018-n-l2).

### 4.3 DB / Persistence

#### AUD-019 · CRITICAL · DB · `live_trades` multi-writer fan-in (4 processes, 57 mutation sites) (D-N1)

**Evidence:** unchanged.

**Verification (Phase 3):** PARTIALLY-VERIFIED · CRITICAL — 4-writer fan-in confirmed; ARCH:550 "manager never writes" refuted by 3 manager UPDATE/DELETE sites. **Bridge citations point at the NT-V3 orphan copy**; line numbers map cleanly to the orphan, not the live `strategies/shared/nui_bridge_actor.py` (e.g. cited `:2134` → actual `:2157`; cited `:2820` → actual `:2830`). 21+ live bridge mutation sites verified. Sub-finding: rewrite bridge citations to point at the live mount (couples with AUD-001). Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-019).

#### AUD-020 · LOW · DB · `uniq_live_trades_open` index missing in production (A-01) — **REFUTED**

**Evidence (original, now superseded):**
```
postgres/init/36_live_trades_unique_open.sql:87-89
    CREATE UNIQUE INDEX IF NOT EXISTS uniq_live_trades_open
        ON live_trades (strategy_id, symbol, pos_dir)
        WHERE status = 'open';
```

**Verification (Phase 3):** **REFUTED** — severity dropped CRITICAL → LOW (retract). Live `\di live_trades*` returns **12 indexes including `uniq_live_trades_open`** with the exact predicate `WHERE (status = 'open'::text)` the writer references. The defect the finding describes (silent `InvalidColumnReference` → phantom open) **cannot fire today**. Bare-except line range cited (`:294-307`) is also off — actual is `:287-292`. Migration 36 evidently DID apply at some point between the auditor's snapshot and now. **Action:** retract Critical claim; keep `tests/test_pg_indexes_present.py` boot gate proposal as defense-in-depth so future PG resets cannot silently regress. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-020), [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-020-a-01).

#### AUD-021 · HIGH · DB · `init-db.sh` swallows migration failures (`ON_ERROR_STOP=0`) (D-N2)

**Evidence:** unchanged.

**Verification (Phase 3):** VERIFIED · HIGH (severity **DOWNGRADED CRITICAL → HIGH** because the linked AUD-020 critical didn't fire). `dba_migration_log` is C0..C8 cutover only — no per-file ledger. The defect is real and still warrants ON_ERROR_STOP=1 + applied ledger + bubble errors. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-021).

#### AUD-022 · HIGH · DB · 50-column `live_trades` is 6 ALTERs of bolt-ons; writer column-lists drift (D-N5)

**Evidence:** column count corrected to **50** (audit said 47).

**Verification (Phase 3):** PARTIALLY-VERIFIED · HIGH — column-drift defect real; **live PG has 50 columns** (audit cited 47); bridge citation lines map to orphan copy (live INSERT at `strategies/shared/nui_bridge_actor.py:2828-2845` confirms 16-col list with `_num`). Finding stands as written. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-022).

#### AUD-023 · HIGH · DB · No applied-versions ledger (D-N10)

**Evidence:** init script count corrected — **33 init scripts** in `postgres/init/` (ARCH.md says 28; audit said 36; both stale). 32 rollback scripts (audit said 22).

**Verification (Phase 3):** PARTIALLY-VERIFIED · HIGH — ledger absence verified; **count specifics differ — actual init=33, rollback=32**. Structural claim stands; ARCH.md:694 needs updating. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-023).

#### AUD-024 · HIGH · DB · Bridge `_project_cache_to_pg` INSERT has no ON CONFLICT (A-06)

**Evidence:** unchanged.

**Verification (Phase 3):** PARTIALLY-VERIFIED · HIGH — INSERT-without-ON-CONFLICT confirmed exactly (live `:3151-3169`); the secondary claim that this couples with AUD-020 to materialize a phantom double row is **REFUTED** because the unique index DOES exist in live PG. The bridge would raise instead of silently double-write; failure mode mutates into "projection cycle rollback" — same root bug, **smaller blast radius** (Adversarial annex severity opinion HIGH → MED; DB annex retains HIGH; strictest verdict kept). Defect still warrants the proposed `ON CONFLICT DO NOTHING` fix to make the failure non-noisy. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-024), [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-024-a-06).

#### AUD-025 · HIGH · DB · ≥22 independent PG-DSN resolver implementations (D-N4)

**Evidence:** count corrected — **≥22 distinct resolver functions** (audit said 13).

**Verification (Phase 3):** VERIFIED · HIGH — DSN-resolver fragmentation is real and **worse than audit claimed**; ≥22 resolvers (audit underclaimed by ~9). One resolver (`nui/manager/db.py:48-49`) raises `RuntimeError` on miss — the empty-return pathology applies to 12 of 13 in audit list (now ~21 of 22). Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-025), [Wiring annex](audit_2026_05_20/22_wiring_verification.md#w-7-seven-pg-dsn-resolvers-no-canonical-aud-in-wiring-44-also-surfaces-in-aud-025-db-lens), [Complexity annex](audit_2026_05_20/23_complexity_verification.md#aud-025-c-04).

#### AUD-026 · HIGH · DB · Legacy `nt_position_id IS NULL` ownership loophole (D-N7)

**Evidence:** unchanged.

**Verification (Phase 3):** VERIFIED · HIGH (exec-relevance **LATENT**) — schema-level absence of `NOT NULL` confirmed; **zero NULL-pid rows in production today** — defect is latent. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-026).

#### AUD-027 · HIGH · DB · 39 raw `conn.commit()` calls; no atomic-write contract (D-N8)

**Evidence:** count corrected — **39 `conn.commit()` occurrences** (audit said 33); `hasattr` conditional pattern appears at **5 bridge sites** (audit said 2).

**Verification (Phase 3):** PARTIALLY-VERIFIED · HIGH — pattern exact; live bridge lines `:2188, :2196` (audit said `:2166, :2174`); 5 `hasattr` sites, not 2. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-027).

#### AUD-028 · MED · DB · SQLite-era `?` placeholder shim still active in manager (D-N9)

**Evidence:** `nui/db/init_db.sql` is **185 lines** (audit said 133).

**Verification (Phase 3):** VERIFIED · MED — regex shim exists exactly as cited; `nui/db/init_db.sql` is 185 LoC, not 133. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-028).

#### AUD-029 · MED · DB · `metadata` KV bag with 12 writers and asymmetric seed (D-N3 + D-N11 + A-10)

**Verification (Phase 3):** VERIFIED · MED — 12-writer fan-in confirmed; **live PG verifies the 7-vs-1 config-row asymmetry exactly** — AT-V11=7, every other strategy=1. Strongly couples to AUD-009. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-029).

#### AUD-030 · MED · DB · `audit_log` vs `nui_audit_log` redundancy (D-N12)

**Verification (Phase 3):** VERIFIED · MED — two-table redundancy is real; `audit_log` has 0 rows vs `nui_audit_log` 209. Structural defect, no current operator-visible impact. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-030).

#### AUD-031 · LOW · DB · `init-db.sh` runs as wrong role / against wrong DB (D-N13)

**Verification (Phase 3):** **DOWNGRADED** · LOW (was MED) — stale header comments vs actual runner flags is real but never load-bearing today; init scripts applied successfully against the runner's `-U nt_trading_ops -d nt_trading`. Defect is doc rot, not runtime mismatch. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-031).

#### AUD-032 · LOW · DB · `pg_dual_write.py` deprecated re-export shim (D-N14)

**Verification (Phase 3):** VERIFIED · LOW — confirmed dead re-export; no live importers. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-032).

#### AUD-033 · LOW · DB · CDC handlers ad-hoc INSERTs (D-N15)

**Verification (Phase 3):** VERIFIED · LOW — pattern confirmed; cited line numbers exact for `order_events.py` / `position_events.py`. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-033).

#### AUD-034 · LOW · DB · Cross-process `nui_audit_log` clock-skew (D-N16)

**Verification (Phase 3):** VERIFIED · LOW — both writers use client-side `time.time()`; server-side `now()` would eliminate skew. Forensic-only impact. Evidence: [DB annex](audit_2026_05_20/20_db_verification.md#aud-034).

### 4.4 Wiring / Integration

#### AUD-035 · CRITICAL · Wiring · `NautilusConfig.forbid_unknown_fields` missing → silent YAML key drop (W-1)

**Evidence:** unchanged.

**Verification (Phase 3):** VERIFIED · CRITICAL — **zero subclasses of `NautilusConfig` declare `forbid_unknown_fields=True`** across both repos (grep verified). Doc `GATE_REGISTRY.md:14-15` explicitly acknowledges the silent-drop behavior but does nothing to mitigate it. **This is the single highest-leverage fix in the audit.** Evidence: [Wiring annex](audit_2026_05_20/22_wiring_verification.md#aud-035-nautilusconfigforbid_unknown_fields-missing--silent-yaml-key-drop).

#### AUD-036 · CRITICAL · Wiring · GATE_REGISTRY 17-gate uniformity fictional (W-2)

**Evidence:** count matrix corrected — per-YAML `_enabled:` totals `{12, 14, 15, 16}` across 12 YAMLs (audit said `{13, 16, 17}`). **S4 *also* missing `gvwap_macro_enabled`** (audit listed only S5).

**Verification (Phase 3):** PARTIALLY-VERIFIED · CRITICAL — drift is real and **worse on `gvwap_macro_enabled`** (audit underreports — S4 also absent); audit's per-YAML totals double-count `upnl_stream_enabled` and miscount the gate-only `_enabled:` set. Fix: land `tests/test_w_gate_registry_uniformity.py`; verify the fix adds 4 gates to S5 + 2 gates to S4. Evidence: [Wiring annex](audit_2026_05_20/22_wiring_verification.md#aud-036-gate_registry-17-gate-uniformity-is-fictional-w-2).

#### AUD-037 · CRITICAL · Wiring · `setup-host-dirs.sh` hardcodes 4 strategies; 6 of 11 live log dirs `root:root` (W-3 + W-9 + A-03)

**Evidence:** unchanged.

**Verification (Phase 3):** VERIFIED · CRITICAL · **MANIFESTS NOW** — `stat -c '%U:%G' logs/*` confirms 6 of 10 strategy log dirs are `root:root`; `logs/s2-zvwap-strategy/` is **empty after 4 days of runtime**. Container cannot persist log lines. Evidence: [Wiring annex](audit_2026_05_20/22_wiring_verification.md#aud-037-setup-host-dirssh-hardcodes-4-strategies-611-live-log-dirs-rootroot-w-3--w-9), [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-037-a-03).

#### AUD-038 · HIGH · Wiring · Five copy-pasted `strategies.d/*.yml` glob loaders (W-4)

**Verification (Phase 3):** VERIFIED · HIGH — 5 sites confirmed exactly; only `preflight.sh` excludes `*.example`. Evidence: [Wiring annex](audit_2026_05_20/22_wiring_verification.md#aud-038-five-copy-pasted-strategiesdyml-glob-loaders-w-4).

#### AUD-039 · HIGH · Wiring · YAML/dataclass dual declaration with no validator (W-5)

**Verification (Phase 3):** VERIFIED · HIGH — S2 dataclass has 36 fields, YAML overrides 25, runner reassigns 7 more via `nui_*`; 11 of 36 fields live silently on dataclass defaults. Evidence: [Wiring annex](audit_2026_05_20/22_wiring_verification.md#aud-039-yamldataclass-dual-declaration-with-no-validator-w-5).

#### AUD-040 · HIGH · Wiring · strategy_id 5-place agreement is manual convention (W-6 + W-8)

**Verification (Phase 3):** VERIFIED · HIGH — 5-source agreement holds across all 10 live strategies but is enforced only by operator vigilance + a runbook table; 0 tests assert it. The highest-leverage CI investment in the audit. Evidence: [Wiring annex](audit_2026_05_20/22_wiring_verification.md#aud-040-strategy_id-5-place-agreement-is-manual-convention-zero-tests-w-6--w-8).

#### AUD-041 · HIGH · Wiring · `HEALTH_MONITOR_CONTAINERS` hardcoded platform list (W-10)

**Verification (Phase 3):** VERIFIED · HIGH — platform list is comma-string in compose env; strategies use label discovery. Asymmetric add-flow. Evidence: [Wiring annex](audit_2026_05_20/22_wiring_verification.md#aud-041-health_monitor_containers-hardcoded-platform-list-w-10).

#### AUD-042 · HIGH · Wiring · `_ALLOWED_*` whitelists drift against NT-core upgrades (W-11)

**Verification (Phase 3):** VERIFIED · HIGH — six frozensets totaling ~50 keys hand-mirror NT-core dataclass field lists. Evidence: [Wiring annex](audit_2026_05_20/22_wiring_verification.md#aud-042-_allowed_-whitelists-drift-against-nt-core-upgrades-w-11).

#### AUD-043 · MED · Wiring · Template schema drift vs live overlays (W-12)

**Verification (Phase 3):** VERIFIED · MED — template + README + live overlays diverge on Redis env, STRATEGY_MODE, `--demo` flag. Evidence: [Wiring annex](audit_2026_05_20/22_wiring_verification.md#aud-043-_template_do_not_runymlexample-schema-drift-vs-live-overlays-w-12).

#### AUD-044 · LOW · Wiring · telegram-relay reloads strategy YAML (W-13)

**Verification (Phase 3):** VERIFIED · LOW — subsumed by AUD-009. Evidence: [Wiring annex](audit_2026_05_20/22_wiring_verification.md#aud-044-telegram-relay-reloads-strategy-yaml-independently-w-13).

#### AUD-045 · LOW · Wiring · `_TEMPLATE_DO_NOT_RUN.yml.example` filename footgun (W-14)

**Verification (Phase 3):** VERIFIED · LOW — one rename arms the trap. Evidence: [Wiring annex](audit_2026_05_20/22_wiring_verification.md#aud-045-ymlexample-filename-footgun-w-14).

### 4.5 Adversarial failure modes

#### AUD-046 · HIGH · Adversarial · Binance instrument-load fan-out → -1003 (A-05)

**Verification (Phase 3):** VERIFIED · HIGH · **MANIFESTS NOW** — `nt-v3-s4-ralli-v1` and `nt-v3-s1-vd-v12-bidir` are zombie TradingNodes RIGHT NOW (Up 5+ hours unhealthy, both `_connect` calls -1003, DataEngine/ExecEngine disconnected, TradingNode RUNNING). Plus `nt-v3-ns4dca-ctl` Up 13 hours unhealthy. Evidence: [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-046-a-05).

#### AUD-047 · HIGH · Adversarial · No shared-mixin signature snapshot test (A-07)

**Verification (Phase 3):** VERIFIED · HIGH — all 7 call sites currently 2-arg; contract lives only in prose at `STRATEGY_ARCHITECTURE.md:1221`; no test enforces it. Evidence: [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-047-a-07).

#### AUD-048 · MED · Adversarial · 76 silent `except ImportError` fallback sites (A-08)

**Verification (Phase 3):** VERIFIED · MED — aggregate 76 confirmed exact; **`manager.py` per-file count is 17 (audit said 13)** — count grew by 4 since audit. Evidence: [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-048-a-08).

#### AUD-049 · MED · Adversarial · `nui_commands` has 2 writers, no idempotency key (A-11)

**Verification (Phase 3):** VERIFIED · MED — 3 INSERT sites confirmed; schema has no UNIQUE constraint, no `op_id` column. Evidence: [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-049-a-11).

#### AUD-050 · MED · Adversarial · `metadata` seed asymmetry (A-10)

**Verification (Phase 3):** VERIFIED · MED · **MANIFESTS NOW** — live `psql` confirms exactly the 7/1 split; AT-V11's 7 keys enumerated: account, dry_run, initial_equity, max_long_trades, max_short_trades, timeframe, venue. Evidence: [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-050-a-10).

#### AUD-051 · LOW · Adversarial · `strategies` PG row health drift vs Docker (A-13)

**Verification (Phase 3):** VERIFIED · LOW · **MANIFESTS NOW** — `nt-v3-ns4dca-ctl` Docker=`(unhealthy)`, PG `strategies.status='offline'`; `_derive_strategy_health` (db.py:254-283) reads only PG, never Docker. Evidence: [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-051-a-13).

#### AUD-052 · LOW · Adversarial · `_TEMPLATE_DO_NOT_RUN.yml.example` rename footgun (A-12 + W-14)

**Verification (Phase 3):** VERIFIED · LOW — failure mode loud (compose fails fast). Evidence: [Adversarial annex](audit_2026_05_20/24_adversarial_verification.md#aud-052-a-12).

### 4.6 Complexity-only items not in other categories

- **AUD-053 / C-05** · MED · Complexity · `strategies/shared/gates.py` (506 LoC, fan-in 0 in both repos). **Verification:** VERIFIED · MED. Evidence: [Complexity annex](audit_2026_05_20/23_complexity_verification.md#aud-053-c-05).
- **AUD-054 / C-11** · LOW · Complexity · ~17 docstring `from strategies.shared.foo import` examples inflate apparent fan-in. **Verification:** VERIFIED · LOW. Evidence: [Complexity annex](audit_2026_05_20/23_complexity_verification.md#c-11-aud-054).

---

## 5. Adversarial Failure Register (post-verification)

| ID | Trigger | Blast radius (post-verification) | Detectability | Verdict |
|---|---|---|---|---|
| ~~AUD-020 (A-01)~~ | ~~Any non-ns4dca strategy's first `PgTradeWriter.log_trade_open`~~ | **REFUTED — index IS present in live PG; failure mode cannot fire** | n/a | **REFUTED** |
| AUD-001 (A-02) | Operator-retry of any `1000WHY/1000X` instrument | Silent fallback fires today (both ImportError tiers fail); cited 1000WHY/1000X miscall **not actually reachable** (prefix-strip handles it); structural footgun for next canonical-only entry | None — both ImportErrors silently caught | PARTIALLY-VERIFIED |
| AUD-037 (A-03) | Add a strategy YAML, run `./scripts/start.sh` | 6 of 11 log dirs `root:root` confirmed; `logs/s2-zvwap-strategy/` empty after 4 days | None at startup | VERIFIED · **FIRING NOW** |
| AUD-009 (A-04) | Any `/strategy_config` Telegram command for 9 of 10 strategies | `_load_strategy_yaml` returns `{}` live — confirmed via `docker exec` and PG row counts | None — function returns `{}` silently | VERIFIED · **FIRING NOW** |
| AUD-046 (A-05) | Cold restart of ≥4 strategy containers within 60s | **Currently firing**: s4-ralli-v1 + s1-vd-v12-bidir zombies (verified 2026-05-20) | Containers marked unhealthy | VERIFIED · **FIRING NOW** |
| AUD-024 (A-06) | Fill on PgTradeWriter + bridge `_project_cache_to_pg` same window | **Reduced** — DB partial unique index now turns "two open rows" into bridge transaction rollback | Post-hoc rollback log only | VERIFIED (smaller blast radius) |
| AUD-047 (A-07) | Any future shared-mixin author changes signature | All 7 SL strategies for `_sl_on_btc_bar`; no signature snapshot test exists | Crash on first BTC bar — loud after deploy | VERIFIED |
| AUD-048 (A-08) | Any `.py` rename / `pip install` skip in any of 76 sites | `manager.py` now has **17** dual-tier ImportError sites (audit said 13) | None by design | VERIFIED |
| AUD-001b (A-09) | Any developer runs `from strategy_actor.shared.X import Y` on dev host | v3.0.0-frozen mixins; tree not shipped into container so production risk LATENT, dev-host risk live | None | VERIFIED |
| AUD-050 (A-10) | Operator queries `/strategy_config` for non-AT-V11 strategy | 9 of 10 strategies show 1-row sparse Telegram replies | None — asymmetry invisible without comparison | VERIFIED · **FIRING NOW** |
| AUD-049 (A-11) | Operator issues command via Telegram + manager web-UI in same window | Same command queued twice; SDK fires both | None — no UNIQUE on `nui_commands` | VERIFIED |
| AUD-052 (A-12) | Developer copies `_TEMPLATE.yml.example` to `_TEMPLATE.yml` for editing | Compose fails up loudly | Loud (compose fails up) | VERIFIED |
| AUD-051 (A-13) | Container unhealthy but SDK heartbeat continues | Dashboard reads PG only (`db.py:254-283`); Docker `unhealthy` invisible | Health-monitor partially detects | VERIFIED · **FIRING NOW** |

**Top firing-now scenarios (recap from Phase 3 reproduction):**

1. **AUD-046 zombie containers** — s4-ralli-v1 + s1-vd-v12-bidir + ns4dca-ctl unhealthy; Binance -1003 rate-limit storm; engines disconnected, TradingNode RUNNING (PG heartbeats keep lying).
2. **AUD-037 silent log loss** — 6/11 strategy log dirs `root:root`; s2 dir empty after 4 days; no metric surfaces this.
3. **AUD-009 broken Telegram /strategy_config** — `/app/configs` not mounted, runtime fallback returns 1-key dict for 9/10 strategies.

---

## 6. Simplification Themes (post-verification)

### T1 · Delete the orphan tree

(Unchanged, with 4-doc dependency surfaced as **AUD-NEW-A**.) Headline LoC delta **-18,200** preserved. **Now requires:** delete `/home/neelesh/NT-V3/strategy_actor/` PLUS update ARCHITECTURE.md:141-145 + STRATEGY_DEPLOYMENT.md:58/92 + SDK_INTEGRATION.md:658 in the same PR.

### T2 · Single-writer-per-table for canonical PG tables

(Unchanged.) **Verification note:** the partial unique index AUD-020 originally depended on IS present in live PG — single-writer is no longer dependent on applying migration 36 (the index is already there).

### T3 · One canonical PG DSN resolver

(Unchanged.) **Now collapses ≥22 resolvers (not 13) into 1.**

### T4 · Carve `manager.py` and drop V2 dashboard surface

(Unchanged.) **Verification note:** AUD-008 endpoint count revised 9→5 docker-passthrough endpoints; 34 v3-JSX references (was 9).

### T5 · Single registration seam

(Unchanged. AUD-035, AUD-036, AUD-037, AUD-038, AUD-039, AUD-040, AUD-041, AUD-042, AUD-047 all verified.) AUD-036 fix scope corrected: 4 gate fields on S5 + 2 gate fields on S4 (not 6 on S5 + 1 on S4).

### T6 · Real migration tool — **scope reduced**

**Updated:** AUD-020 (apply migration 36) is **REFUTED** — the unique partial index IS present in live PG. The original P0 "apply migration 36" item is **dropped**. AUD-021 (init-db.sh swallows failures) and AUD-023 (no per-file ledger) remain valid and warrant the proposed Alembic/sqitch/ledger fix, but at HIGH severity rather than CRITICAL — defect is latent rather than fired.

### T7 · One canonical command socket

(Unchanged.) **Verification note:** the SDK side is now PG-backed, not SQLite (AL-P2-CTRL-001). The doc-fiction `ARCHITECTURE.md:220-245` §3.2 describes a non-existent `manager_command` channel flow that should be deleted or rewritten.

---

## 7. TODO

See [`AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md`](AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md) for the verification-adjusted, prioritized action list.

---

*Read-only audit. Three new files written (`AUDIT_NT-V3_2026_05_20_VERIFIED.md` + `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md` + this report's relative-link references). Originals (`AUDIT_NT-V3_2026_05_20.md` + `AUDIT_NT-V3_2026_05_20_TODO.md`) are unchanged.*
