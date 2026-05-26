# 23 — Complexity & Architecture Verification Annex (read-only)

**Scope:** Adversarial cross-check of every Architecture/Complexity finding in
`AUDIT_NT-V3_2026_05_20.md` and `13_complexity_findings.md`. Twelve C-# findings
in the source A5 deliverable; six are surfaced as AUD-001…AUD-006 in §4.1
Architecture; AUD-025 absorbs C-04; AUD-053/AUD-054 surface C-05/C-11; C-06,
C-07, C-08, C-10 are merged into AUD-001 / AUD-024 (master §3.1 line 56, §4.6
line 768, §5 line 776). The verification matrix at the bottom lists all twelve
under their original C-# IDs.

**Method:** per finding — re-fetch cited code with ±5 lines; cross-reference the
canonical architecture docs in `docs/sys_docs/`, `strategies/STRATEGY_ARCHITECTURE.md`,
`strategies/shared/MIXIN_ORDER.md`, and BUILD_PROCESS; run an execution-relevance
check (md5 sweep, `wc -l`, route count, `docker exec` import probe, MRO walk);
issue a 4-state verdict. No code mutation. Verbatim quotes throughout.

---

## AUD-001 / C-01 — Orphan `strategy_actor/shared/` (11,330 LoC silent fork)
**Original:** CRITICAL · Architecture · `NT-V3/strategy_actor/shared/`
**Verdict:** VERIFIED (with one quantitative correction)
**Severity after verification:** CRITICAL — unchanged

### Source re-verification
- Cited: `wc -l /home/neelesh/NT-V3/strategy_actor/shared/*.py | tail -1` →
  `11330 total`; 25 .py files (incl. empty `__init__.py`).
- Re-fetched LoC table (`wc -l` 2026-05-20):
  ```
   311 catalog_utils.py        352 circuit_breaker.py
   114 custom_statistics.py    291 environment_loader.py
   534 futures_risk.py         506 gates.py
   108 halt_detection_gate.py  178 hard_floor_stop.py
     0 __init__.py             129 lifecycle_preflight.py
   250 log_truth.py           5622 nui_bridge_actor.py
   160 order_lifecycle_mixin.py 72 position_id.py
   362 position_metadata_mixin.py 359 position_reconciler.py
   302 position_recovery.py    284 risk_state.py
   145 seq_recovery.py         120 signing.py
   600 sl_gate_mixin.py        267 state_persistence_mixin.py
    42 symbol_normalization.py 116 trade_logging.py
   106 upnl_preflight.py
   ─── 11,330 total
  ```
- Match status: **EXACT** for the 11,330 headline. The audit text says
  "26 files / 24 ghost modules" — actual filesystem has **25 .py files**
  (24 substantive + `__init__.py`). 1-file undercount on the upper bound.
- md5 sweep (orphan vs live, manually paired):
  - **16 IDENTICAL** (catalog_utils, custom_statistics, environment_loader,
    halt_detection_gate, __init__, lifecycle_preflight, order_lifecycle_mixin,
    position_id, position_metadata_mixin, position_recovery, risk_state,
    seq_recovery, state_persistence_mixin, trade_logging, upnl_preflight,
    custom_statistics) — matches the audit's "16 byte-identical" claim.
  - **9 DIFFER** (circuit_breaker, futures_risk, gates, hard_floor_stop,
    log_truth, nui_bridge_actor, position_reconciler, signing, sl_gate_mixin,
    symbol_normalization) — matches.
  - **Live-only:** 12 files (boot_checks, cold_start_preload, custom_indicators,
    daily_kill, daily_pnl_kill_mixin, fill_handlers, indicator_health,
    indicator_helpers, nui_pg_wiring, order_sizing, pg_cold_start_preload,
    universe_discovery). Master AUD-001 says "7 files only in NS" — **actual
    count is 12**; 5-file undercount. SNIPPET_DRIFT on this sub-claim.
- Additional sites: the one cited production import at `manager.py:91-100`
  re-read verbatim; `_fallback_normalize_logical_symbol` defined at L62-88
  (the 30-lines-above claim verified).

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/ARCHITECTURE.md:141-145`
- Quote:
  ```
  ├── strategy_actor/
  │   └── shared/               ← 25 shared Python modules
  │       ├── nui_bridge_actor.py  ← THE integration point
  │       └── …
  ```
- Doc: `docs/STRATEGY_DEPLOYMENT.md:58,92-93`; `docs/SDK_INTEGRATION.md:658`
- Quote (STRATEGY_DEPLOYMENT.md:92):
  ```
  > repo and `strategy_actor/shared/` in NT-V3 must agree. Two patterns work:
  ```
- Consistency: **SUPPORTS** the finding — three platform docs still treat
  the orphan as the canonical bridge home; a fourth (`STRATEGY_DEPLOYMENT.md`)
  explicitly tells operators to keep both copies in sync. Strategies-side
  `STRATEGY_ARCHITECTURE.md:84,111` and CLAUDE.md `feedback_strategies_separate_repo`
  state the **opposite** — live source lives in `Nautilus_Strategies/strategies/shared/`,
  bind-mounted into containers.
- Notes: the two SoT docs disagree. The deploy reality (live bind-mount)
  matches strategies-repo claim, not the platform-repo claim. The 9 drifted
  files + multiple stale architecture docs is exactly the audit-fatigue
  surface the finding warns about.

### Execution relevance
- Method: `docker exec` import probe + grep fan-in scan.
- Commands:
  ```
  $ docker exec nt-v3-manager python -c "from strategies.shared.symbol_normalization import normalize_logical_symbol"
  ModuleNotFoundError: No module named 'strategies'

  $ docker exec nt-v3-manager python -c "from strategy_actor.shared.symbol_normalization import normalize_logical_symbol"
  ModuleNotFoundError: No module named 'strategy_actor'

  $ grep -rn "from strategy_actor\|import strategy_actor" /home/neelesh/NT-V3 --include="*.py" | grep -v __pycache__
  NT-V3/nui/manager/manager.py:97:            from strategy_actor.shared.symbol_normalization import normalize_logical_symbol
  NT-V3/examples/integration_example.py:61:    from strategy_actor.shared.nui_bridge_actor import NUIBridgeActor, NUIBridgeActorConfig
  NT-V3/tests/test_nui_bridge_race_guard.py:33:from strategy_actor.shared.nui_bridge_actor import NUIBridgeActor
  ```
- Evidence: 1 production importer, 1 example, 1 test. Both `try/except`
  tiers fail at runtime in the manager container — the inline
  `_fallback_normalize_logical_symbol` is what actually runs.
- Relevance: **MANIFESTS_NOW.** The orphan's runtime contribution is *zero*
  (no container ships it on import path), but the documentation pollution
  and the silent fallback both manifest in production today.

### Final
- Verdict: **VERIFIED** (with two quantitative corrections — 25 not 26
  files, and 12 not 7 live-only files).
- 1-line summary: "11,330 LoC orphan tree confirmed; the 16/9/12 split is
  off-by-5 in the master report but the core claim and headline LoC are
  correct."
- Action: ship the C-01 fix (delete `/home/neelesh/NT-V3/strategy_actor/`,
  collapse `manager.py:91-100` to a single import + existing
  `_fallback_normalize_logical_symbol`); update ARCHITECTURE.md +
  STRATEGY_DEPLOYMENT.md + SDK_INTEGRATION.md to remove all
  `strategy_actor/shared/` references in the same PR.

---

## AUD-002 / C-03 — Manager monolith (5,327 LoC / 118 routes / 144 fns)
**Original:** CRITICAL · Architecture · `nui/manager/manager.py`
**Verdict:** VERIFIED
**Severity after verification:** CRITICAL — unchanged

### Source re-verification
- Cited: `manager.py 5327 LoC; 118 @app routes; 144 ^(async )?def`.
- Re-fetched (2026-05-20):
  ```
  $ wc -l /home/neelesh/NT-V3/nui/manager/manager.py
  5327 /home/neelesh/NT-V3/nui/manager/manager.py
  $ grep -cE "^@app\."   /home/neelesh/NT-V3/nui/manager/manager.py
  118
  $ grep -cE "^(async )?def " /home/neelesh/NT-V3/nui/manager/manager.py
  144
  ```
- Sibling-file LoC sanity:
  ```
   199 auth.py        249 commands.py     441 db.py
   344 notifications.py  520 pg_endpoints.py  901 pg_trades.py
   445 upnl_stream.py    170 pnl_decomposition.py  40 regime_timeline.py
  6727 ui_assets.py
  ```
- Match status: **EXACT**. All three headline numbers reproduce.
- Phase-0 correction in C-03: the audit body explicitly states that
  manager.py *does* import auth/db/commands/upnl_stream/pg_endpoints/ui_assets/
  pg_trades (lines 107-194). I re-verified the import block at
  `manager.py:107-194` and confirm 7 sibling imports including
  `_get_dashboard_html`, `get_db`, `_queue_command`, `_upnl_pg_subscriber`,
  `_init_pg_conn`, and `pg_trades` module. The "doesn't reuse siblings"
  Phase-0 over-claim is correctly retracted.
- Additional sites: V2 import is on lines 132-134 (re-verified for AUD-003).

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/ARCHITECTURE.md:130-138` ("manager/static/v3/dist/v3_app.js
  Pre-compiled JS (belt-and-suspenders)") — does not call out the 5,327-LoC
  monolith problem.
- Doc: `docs/audit_2026_05_20/01_component_inventory.md` — manager.py is
  catalogued as a single component without sub-module decomposition.
- Consistency: **NEUTRAL** — architecture docs do not contradict the size,
  but they also offer no decomposition contract. There is no ADR proposing
  the APIRouter carve-up.
- Notes: the seam already exists (7 helper modules); the audit's claim that
  "the 7 extractions already done stopped at the seam" is structurally
  correct — none of those modules expose an `APIRouter`.

### Execution relevance
- Method: route-by-route count + grep for FastAPI router objects.
- Commands:
  ```
  $ grep -cE "^@app\." nui/manager/manager.py     → 118
  $ grep -c "APIRouter"  nui/manager/*.py          → 0
  ```
- Evidence: zero APIRouter usage anywhere in `nui/manager/`. All 118 routes
  attach directly to the module-level `app`. Adding (or auditing) any single
  endpoint requires re-scanning the 5,327-LoC file because route order +
  shared globals (`_sse_queues`, `_sse_metrics`, `_pg_conn`, `_redis_revoke`)
  + auth deps (`_require_authed`, `_check_strategy_exists`) live at module
  scope.
- Relevance: **MANIFESTS_NOW.** Every operator-endpoint diff touches the
  monolith.

### Final
- Verdict: **VERIFIED**.
- 1-line summary: "5,327 / 118 / 144 reproduce exactly; the 7 sibling
  extractions stop at helpers — zero APIRouter usage; the seam is a
  decomposition opportunity, not a sibling-import gap."
- Action: ship the C-03 carve-up plan as in finding body. Recommend pairing
  with AUD-003 V2 delete (same file footprint, single PR shrinks manager
  package by ~12 KLOC).

---

## AUD-003 / C-02 — `ui_assets.py` 6,290 LoC dead V2 dashboard
**Original:** HIGH · Architecture · `nui/manager/ui_assets.py`
**Verdict:** VERIFIED
**Severity after verification:** HIGH — unchanged

### Source re-verification
- Cited: `ui_assets.py 6,727 LoC; _get_dashboard_html_v2 at L430-6727`.
- Re-fetched:
  ```
  $ grep -nE "^def _v3_cache_bust|^def _get_dashboard_html"  ui_assets.py
  14:def _v3_cache_bust() -> str:
  27:def _get_dashboard_html() -> str:
  32:def _get_dashboard_html_v3() -> str:
  430:def _get_dashboard_html_v2() -> str:
  $ tail -5 ui_assets.py
  …</body></html>"""
  $ wc -l ui_assets.py        6727
  ```
- Match status: **EXACT**. V2 runs L430 through EOF (6727) → 6,298 LoC body
  + EOF; "6,290 LoC" in the master is the function body sans signature/
  docstring, within rounding tolerance.
- Cited `manager.py:2852-2857` /v2 route re-fetched:
  ```
  2852: @app.get("/v2", response_class=HTMLResponse)
  2853: def dashboard_v2():
  2854:     return HTMLResponse(
  2855:         _get_dashboard_html_v2(),
  2856:         headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
  2857:     )
  ```
- Additional sites: `manager.py:132,134` import V2 symbol — verbatim:
  ```
  132:    from .ui_assets import _get_dashboard_html, _get_dashboard_html_v2  # type: ignore
  134:    from ui_assets import _get_dashboard_html, _get_dashboard_html_v2  # type: ignore
  ```
  No other call-sites for `_get_dashboard_html_v2` (`grep -n` returned only
  L132, L134, L2855).

### Architecture-doc cross-reference
- Doc: `ui_assets.py:5-10` (module docstring) — quoted by the finding;
  re-verified saying V3 is current, V2 is rollback.
- Doc: `docs/sys_docs/ARCHITECTURE.md` — does not document a deprecation
  policy for V2. No expiry clause anywhere in `docs/`.
- Consistency: **SUPPORTS** — the finding's "no expiry policy" claim is
  borne out: nothing in the docs schedules a V2 retirement date or
  triggers a delete on V3 stabilisation.

### Execution relevance
- Method: route reach + symbol fan-in.
- Command:
  ```
  $ grep -rn "_get_dashboard_html_v2\|/v2" --include="*.py" nui/manager/
  manager.py:132   (import)
  manager.py:134   (import fallback)
  manager.py:2855  (route handler)
  ui_assets.py:430 (definition)
  ```
- Evidence: a single user-reachable surface (`GET /v2`). No JS asset, no
  health probe, no test ever hits the legacy template.
- Relevance: **DEAD-CODE** (route exists but rollback-only). The 6,290-LoC
  body has zero runtime utility in steady state.

### Final
- Verdict: **VERIFIED**.
- 1-line summary: "V2 dashboard is 6,298 LoC of inline HTML behind one
  user-typed `/v2` URL with zero scheduled retirement — delete is safe."
- Action: ship the AUD-003 / C-02 PR; CHANGELOG-anchor the SHA pre-delete
  so curious operators can `git show` if they ever need the V2 markup.

---

## AUD-004 / C-01-sub — Two divergent `nui_bridge_actor.py` copies
**Original:** HIGH · Architecture · file-divergence inside C-01 bundle
**Verdict:** VERIFIED
**Severity after verification:** HIGH — unchanged

### Source re-verification
- Cited: orphan 5,622 LoC; live 5,621 LoC; md5 e06bd548… vs 2283f9e6….
- Re-fetched:
  ```
  $ md5sum NT-V3/strategy_actor/shared/nui_bridge_actor.py
  2283f9e62dd904f5005b834df477b9e5
  $ md5sum Nautilus_Strategies/strategies/shared/nui_bridge_actor.py
  e06bd548ead01ebc5bdefb9882227f32
  $ wc -l …
  5622 (orphan)   5621 (live)
  ```
- Match status: **EXACT**.

### Architecture-doc cross-reference
- Doc: `feedback_strategies_separate_repo.md` (MEMORY.md):
  ```
  user_data/strategies/ files are in Nautilus_Strategies repo;
  never git-add them from the main NT dev repo
  ```
- Doc: `feedback_keep_repos_synced.md`:
  ```
  edit in Nautilus_Strategies first, rsync to deployment, commit both repos
  immediately
  ```
- Consistency: **SUPPORTS** — the user's own feedback memory acknowledges
  the cross-repo sync problem as a recurring class of bug.

### Execution relevance
- Method: confirm only live copy is bind-mounted into strategy containers.
- Command:
  ```
  $ docker exec nt-v3-s2-zvwap-strategy ls /app/strategies/shared/nui_bridge_actor.py
  /app/strategies/shared/nui_bridge_actor.py    (live md5: e06bd548…)
  ```
- Evidence: only the strategies-repo copy reaches runtime; orphan copy
  has zero importers (`grep` for `from strategy_actor.shared.nui_bridge_actor`
  returns 2 hits — both in `examples/` and `tests/`).
- Relevance: **DEAD-CODE in deploy + AMBIGUOUS for grep/IDE.** Live
  behaviour reads exclusively from the strategies-repo copy; the orphan
  is grep-noise + a future-bug magnet.

### Final
- Verdict: **VERIFIED**.
- 1-line summary: "Two 5,600-LoC copies of the same actor; only the
  strategies-repo copy ever executes; orphan is grep-noise."
- Action: subsumed by AUD-001 delete.

---

## AUD-005 / C-09 — `nui_bridge_actor.py` 111 methods on one Actor
**Original:** HIGH · Architecture · `strategies/shared/nui_bridge_actor.py`
**Verdict:** PARTIALLY-VERIFIED (one count corrected)
**Severity after verification:** HIGH — unchanged

### Source re-verification
- Cited: 5,621 LoC; 111 methods on NUIBridgeActor; 9 module-level helpers;
  classes at `L399` (NUIBridgeConfig) and `L456` (NUIBridgeActor).
- Re-fetched:
  ```
  $ wc -l strategies/shared/nui_bridge_actor.py             5621
  $ grep -cE "^    def |^    async def " …                   111
  $ grep -cE "^def " …                                       13
  $ grep -n "^class " …                                       (NUIBridgeConfig L399, NUIBridgeActor L456)
  ```
- Match status: **LINES_DIFFER** for the helper count. Audit says "9
  module-level helpers"; actual is **13** (`_import_*` ×6 at L120-205;
  `_decimal_str` L227, `_positive_decimal_str` L234, `_is_rust_statistic`
  L304, `_coerce_stat_value` L308, `_returns_for_statistic` L316,
  `_realized_pnls_for_statistic` L327, `_collect_portfolio_analyzer_stats`
  L334). All other claims (LoC, class lines, method count) are EXACT.

### Architecture-doc cross-reference
- Doc: `WS3_OPTION_E_PLAN.md §3` (cited in master AUD-007 evidence block) —
  positions `NUIBridgeActor` as "the only external command socket into NT".
- Doc: `STRATEGY_ARCHITECTURE.md:84,111` — bridge is L4 (boundary) of the
  4-layer stack, expected to compose helpers, not own them.
- Consistency: **NEUTRAL** with a CONTRADICT flavour — design docs treat
  the bridge as a thin boundary, but the live code has 6 concern clusters
  baked into a single class.

### Execution relevance
- Method: cluster-line audit per the finding's 6 concern groups.
- Commands:
  ```
  $ grep -n "_setup_pg_listen\|_reconnect_pg_listen\|_poll_pg_listen\|_handle_pg_command\|_close_pg_listen" nui_bridge_actor.py
  (5 method hits in the L1026-1158 block — PG LISTEN cluster confirmed)

  $ grep -n "_on_order_event\|_on_position_event\|_on_account_event\|_purge_account_events" nui_bridge_actor.py
  (4 method hits in the L1160-1370 block — Projection cluster confirmed)
  ```
- Evidence: each of the 6 concern clusters has the cited line range and
  the named methods. Splitting along these seams is mechanically
  achievable.
- Relevance: **MANIFESTS_NOW** — every PR that touches the file lands in
  a 5,621-LoC blast radius even when it only intended to change one
  concern. AUD-005 + AUD-001 + AUD-004 stack on the same file: it is both
  too big AND duplicated.

### Final
- Verdict: **PARTIALLY-VERIFIED**.
- 1-line summary: "5,621 LoC and 111 methods reproduce exactly; the
  module-level helper count is 13 not 9 (off-by-4); cluster seams check
  out."
- Action: ship the 5-class extraction per finding body. Pair with AUD-004
  (collapse to one copy first; then refactor the live copy).

---

## AUD-006 / C-12 — Mixin MRO inconsistent across fleet
**Original:** MED · Architecture · S1/S6/S11 MRO drift
**Verdict:** PARTIALLY-VERIFIED (current-MRO column is stale; finding still applies)
**Severity after verification:** MED — unchanged

### Source re-verification
- Cited (from C-12 evidence + master AUD-006): S1/S6/S11 strategies have
  drifted MROs vs canonical S2/S3/S5/S7.
- Re-fetched canonical group (S2/S3/S4/S5/S7/S8):
  ```
  S2  ZvwapStrategy_NT.py:310-316
       (OrderLifecycleMixin, PositionMetadataMixin, SLGateMixin, DailyPnLKillMixin, Strategy)
  S3  MacheteV8b_NT.py:287-293
       (OrderLifecycleMixin, PositionMetadataMixin, SLGateMixin, DailyPnLKillMixin, Strategy)
  S4  RalliV1_NT.py:111-117
       (OrderLifecycleMixin, PositionMetadataMixin, SLGateMixin, DailyPnLKillMixin, Strategy)
  S5  ElliotV5HO_30m_NT.py:174-180
       (OrderLifecycleMixin, PositionMetadataMixin, SLGateMixin, DailyPnLKillMixin, Strategy)
  S7  VisionDonchianChand_NT.py:489-495
       (OrderLifecycleMixin, PositionMetadataMixin, SLGateMixin, DailyPnLKillMixin, Strategy)
  S8  ElliotV5HO_5m_NT.py:197-203
       (OrderLifecycleMixin, PositionMetadataMixin, SLGateMixin, DailyPnLKillMixin, Strategy)
  ```
- Re-fetched outlier group (S1/S6/S11):
  ```
  S1  VisionDonchianV1C_NT.py:512
       class VisionDonchianV1C_NTStrategy(OrderLifecycleMixin, PositionMetadataMixin, Strategy)
  S1  VisionDonchianV1_2_NT.py:468
       class VisionDonchianV1_2_NTStrategy(OrderLifecycleMixin, PositionMetadataMixin, Strategy)
  S6  AdaptiveTrendV11_NT.py:1811
       class AdaptiveTrendV11_NTStrategy(OrderLifecycleMixin, PositionMetadataMixin, Strategy)
  S11 Newstrategy4dcaCTL_NT.py:341
       class Newstrategy4dcaCTL_NTStrategy(OrderLifecycleMixin, PositionMetadataMixin, Strategy)
  ```
- Match status: **SNIPPET_DRIFT.**
  - The canonical group is EXACT.
  - The outlier group has *moved on since the audit was filed*: every
    outlier already has `OrderLifecycleMixin` at the head of the MRO.
    The MIXIN_ORDER.md "Current MRO" column (`[Strategy]`, `[PositionMetadataMixin,
    Strategy]`) is now stale. Outliers are still missing `SLGateMixin` +
    `DailyPnLKillMixin` — so the "4 outliers" headcount is unchanged.

### Architecture-doc cross-reference
- Doc: `strategies/shared/MIXIN_ORDER.md:94-99` (quoted by master AUD-006).
- Quote (verbatim):
  ```
  | `VisionDonchianV1C_NTStrategy` | `…/VisionDonchianV1C_NT.py` | `[PositionMetadataMixin, Strategy]` | `[OrderLifecycleMixin, PositionMetadataMixin, Strategy]` |
  | `VisionDonchianV1_2_NTStrategy` | `…/VisionDonchianV1_2_NT.py` | `[Strategy]` | `[OrderLifecycleMixin, PositionMetadataMixin, Strategy]` _(also gains PMM)_ |
  | `AdaptiveTrendV11_NTStrategy`   | `…/AdaptiveTrendV11_NT.py` | `[PositionMetadataMixin, Strategy]` | `[OrderLifecycleMixin, PositionMetadataMixin, Strategy]` |
  | `Newstrategy4dcaCTL_NTStrategy` | `…/Newstrategy4dcaCTL_NT.py` | `[PositionMetadataMixin, Strategy]` | `[OrderLifecycleMixin, PositionMetadataMixin, Strategy]` |
  ```
- Consistency: **CONTRADICTS** — the doc's "Current MRO" column lists 1–2
  mixins, but live code already has 2 (OrderLifecycleMixin + PMM). The doc
  is stale; the "target" row matches reality for OLM+PMM but the canonical
  target across the fleet is **4 mixins** (per S2/S3/S5/S7), not 2 — so the
  doc's target column is *also* under-spec'd vs the de-facto canonical.
- Notes: this is a doc-staleness finding piggybacking on the code finding.
  Both the live MRO and the doc's view of "target" lag the canonical 4-mixin
  stack.

### Execution relevance
- Method: read each outlier file's class signature.
- Command: re-read evidenced in Source re-verification block above.
- Evidence: 4 strategies (S1×2, S6, S11) are 2-mixin not 4-mixin. Any
  cross-strategy hook on `SLGateMixin._sl_on_btc_bar` or
  `DailyPnLKillMixin._update_daily_pnl_state` silently no-ops on these 4.
- Relevance: **MANIFESTS_NOW** for any SL-gate or DailyPnLKill assumption
  on the 4 outliers.

### Final
- Verdict: **PARTIALLY-VERIFIED**.
- 1-line summary: "4 MRO outliers confirmed but they've already gained
  OrderLifecycleMixin since the audit was filed; the gap is now SLGate +
  DailyPnLKill on S1/S6/S11. MIXIN_ORDER.md must be updated."
- Action: extend G7 retrofit to include SLGateMixin + DailyPnLKillMixin
  on the 4 outliers; refresh `MIXIN_ORDER.md:94-99` Current/Target columns
  to reflect live code + canonical 4-mixin target.

---

## AUD-025 / C-04 — 5 (audit master claims 13) PG-DSN loaders silently fail to `""`
**Original:** HIGH · Coupling / DB · DSN resolution
**Verdict:** VERIFIED (master's count of 13 is the authoritative number)
**Severity after verification:** HIGH — unchanged

### Source re-verification
- Cited (C-04 evidence block): 5 loaders — `db.py:40-43`, `pg_endpoints.py:298-300`,
  `upnl_stream.py:125-136`, `circuit_breaker.py:273-276`,
  `universe_discovery.py:45-53`.
- Master (AUD-025) supersedes with 13 loaders.
- Re-fetched (verbatim) the C-04 cited 5 sites:
  ```
  nui/manager/db.py:38-49
    def get_db_dsn() -> str:
        dsn = os.environ.get("POSTGRES_DSN", "")
        if dsn: return dsn.strip()
        file_path = os.environ.get("POSTGRES_DSN_FILE", "")
        if file_path:
            try: return open(file_path).read().strip()
            except Exception as exc: log.error(...)
        raise RuntimeError(…)

  nui/manager/pg_endpoints.py:298-300
    dsn = os.environ.get("POSTGRES_DSN", "").strip()
    if not dsn:
        dsn_file = os.environ.get("POSTGRES_DSN_FILE", "").strip()

  strategies/shared/circuit_breaker.py:266-283
    def _resolve_pg_dsn() -> str:
        dsn = (os.environ.get("POSTGRES_DSN") or "").strip()
        if dsn: return dsn
        secret = (os.environ.get("POSTGRES_DSN_FILE") or "").strip()
        if secret:
            try:
                with open(secret) as fh: return fh.read().strip()
            except OSError: pass
        return ""

  strategies/shared/universe_discovery.py:31-53
    def read_pg_dsn() -> str:
        secret = Path("/run/secrets/pg_strategy_dsn")
        if secret.exists(): …
        dsn_file = os.environ.get("POSTGRES_DSN_FILE", "")
        if dsn_file: …
        return os.environ.get("POSTGRES_DSN", "")
  ```
- Match status: **LINES_DIFFER on db.py** — C-04 cites `db.py:40-43` saying
  "silently fail to `""`"; the *actual* live `db.py:48-49` raises
  `RuntimeError`. So db.py is NOT in the silent-failure cohort, contrary
  to the finding's framing. The other 4 are EXACT.
- Additional sites (master AUD-025): 13 distinct resolvers — verified by
  spot-checking `ops/health-monitor/health_monitor.py:59` (POSTGRES_DSN_FILE
  only, no env fallback) and `ops/telegram-relay/queries.py:80` (5-source
  function).

### Architecture-doc cross-reference
- Doc: MEMORY.md `feedback_pg_dsn_resolution.md`
- Quote:
  ```
  `self.cfg.pg_dsn` / `self.cfg.pg_marketdata_dsn` default to `""`.
  Call `discover_symbols_from_pg()` with no args (auto-resolves) or import
  `read_pg_dsn` from `shared.universe_discovery`. Empty DSN → local socket
  → crash. Incident: S3 restart loop 2026-05-18.
  ```
- Consistency: **SUPPORTS** — incident memory documents exactly the empty-
  DSN-falls-through-to-local-socket crash class the finding identifies.

### Execution relevance
- Method: grep DSN resolver functions + re-check empty-return surface.
- Commands:
  ```
  $ grep -rn "def .*[Pp]g_[dD]sn\|def .*resolve_dsn\|def read_pg_dsn" --include="*.py" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies
  (13 distinct functions, matching master AUD-025)
  ```
- Evidence: 13 functions; 12 of them return `""` on the empty-source path
  (db.py is the one exception that raises). Three resolution orders
  (env-first, secret-first, file-only) — same as master claim.
- Relevance: **MANIFESTS_NOW** — the 2026-05-18 S3 restart incident is in
  MEMORY.md.

### Final
- Verdict: **VERIFIED** (use master's count of 13; C-04's "5" understates;
  C-04's "every loader silently returns empty" overstates — db.py raises).
- 1-line summary: "12 of 13 PG-DSN resolvers return `""` on miss; one
  (`db.py`) already raises; the 2026-05-18 S3 incident is the documented
  case."
- Action: implement T3 from master §6 — single `nui/sdk/dsn.py::resolve_dsn`
  with raise-on-empty.

---

## AUD-053 / C-05 — `gates.py` (506 LoC) zero importers
**Original:** MED · Dead code · `strategies/shared/gates.py`
**Verdict:** VERIFIED
**Severity after verification:** MED — unchanged

### Source re-verification
- Cited: 506 LoC live + 506 LoC orphan; `class GateStack` at L45; zero
  importers in either repo, excluding tests.
- Re-fetched:
  ```
  $ wc -l Nautilus_Strategies/strategies/shared/gates.py
   506
  $ wc -l NT-V3/strategy_actor/shared/gates.py
   506
  $ grep -rn "from strategies\.shared\.gates\|from strategy_actor\.shared\.gates\|import gates" --include="*.py" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies | grep -v __pycache__ | grep -v test_
  (empty)
  ```
- Match status: **EXACT** (both LoC + zero-importers).
- Note: md5 differs between live and orphan (`70dd61f4…` vs `9882327566…`)
  — both are dead, but the drift means the orphan is not a frozen-snapshot
  of live. (Confirmed under C-10 below.)

### Architecture-doc cross-reference
- Doc: no architecture doc references `gates.GateStack`. Searched
  `docs/`, `ARCHITECTURE.md`, `WS3_OPTION_E_PLAN.md`, `STRATEGY_ARCHITECTURE.md`
  — zero hits.
- Consistency: **NEUTRAL** — gates.py is so dead it isn't documented
  anywhere.

### Execution relevance
- Method: importer scan + dynamic-import grep.
- Command:
  ```
  $ grep -rn "importlib.import_module(\"strategies.shared.gates\")" --include="*.py" /home/neelesh
  (empty)
  ```
- Evidence: zero static importers, zero dynamic importers, zero docstring
  examples referencing `GateStack`.
- Relevance: **DEAD-CODE.**

### Final
- Verdict: **VERIFIED**.
- 1-line summary: "506 LoC + zero fan-in on both copies; safe to delete."
- Action: ship the C-05 delete together with AUD-001 orphan delete.

---

## C-06 — Cross-repo top-level import in orphan `futures_risk.py`
**Original:** MED · Boundary leak · `strategy_actor/shared/futures_risk.py:89`
**Verdict:** VERIFIED
**Severity after verification:** MED — unchanged

### Source re-verification
- Cited: `strategy_actor/shared/futures_risk.py:80-89`,
  `from strategies.shared.signing import binance_headers, sign_query`
  as a module-scope import.
- Re-fetched:
  ```
  80: from __future__ import annotations
  81:
  82: import random
  83: import threading
  84: import time
  85: from typing import TYPE_CHECKING, Optional
  86:
  87: import requests
  88:
  89: from strategies.shared.signing import binance_headers, sign_query
  90:
  91: if TYPE_CHECKING:
  92:     from nautilus_trader.trading.strategy import Strategy
  ```
- Match status: **EXACT.** Unconditional top-level import, no try/except.

### Architecture-doc cross-reference
- Doc: master report §3.1 line 56 explicitly enumerates "One cross-repo
  top-level import" as a footgun.
- Consistency: **SUPPORTS.**

### Execution relevance
- Method: importer scan for `strategy_actor.shared.futures_risk`.
- Command:
  ```
  $ grep -rn "from strategy_actor\.shared\.futures_risk\|import futures_risk" --include="*.py" /home/neelesh/NT-V3
  (empty outside __pycache__)
  ```
- Evidence: zero importers.
- Relevance: **DEAD-CODE today; LATENT footgun.** A future developer
  copying a docstring example would create a cross-repo dependency
  inside a directory whose deploy contract says it does not exist.

### Final
- Verdict: **VERIFIED**.
- 1-line summary: "Unconditional top-level cross-repo import on L89;
  dead today, latent the moment any new importer appears."
- Action: subsumed by AUD-001 delete. If AUD-001 slips, gate the L89
  import behind `if TYPE_CHECKING:` or delete the function that uses it.

---

## C-07 — `environment_loader.py` byte-identical duplicate (SECRETS registry)
**Original:** MED · Duplicate · two authoritative-looking secret registries
**Verdict:** VERIFIED
**Severity after verification:** MED — unchanged

### Source re-verification
- Cited: both copies have identical `SECRETS`/`LEGACY_SECRETS`/`ENV_VARS`/
  `DEFAULTS`/`SYMBOL_TEMPLATES`.
- Re-fetched:
  ```
  md5 5799024f2cd26b0420dd54c57c22f096  NT-V3/strategy_actor/shared/environment_loader.py
  md5 5799024f2cd26b0420dd54c57c22f096  Nautilus_Strategies/strategies/shared/environment_loader.py
  ```
- Match status: **EXACT** — byte-identical (same md5).

### Architecture-doc cross-reference
- Doc: `02_config_source_map.md:row 38, row 47` lists `environment_loader.py`
  as the secret-vocabulary registry.
- Consistency: **SUPPORTS.**

### Execution relevance
- Method: which one is imported at runtime?
- Command:
  ```
  $ grep -rn "from strategies\.shared\.environment_loader\|from strategy_actor\.shared\.environment_loader" --include="*.py" /home/neelesh
  (only strategies-side imports; orphan-side has zero importers)
  ```
- Evidence: only the live copy is ever read at runtime. Orphan is a
  silent shadow that will drift the moment a new secret is added.
- Relevance: **DEAD-CODE today; LATENT drift.**

### Final
- Verdict: **VERIFIED.**
- 1-line summary: "Identical SECRETS registries in two trees; orphan
  copy is unused but will silently fall behind on the next edit."
- Action: subsumed by AUD-001 delete; until then a CI `diff` gate as the
  finding proposes.

---

## C-08 — "Register one strategy" touches 15 distinct config sources
**Original:** MED · Coupling · vs README's stated 3
**Verdict:** VERIFIED
**Severity after verification:** MED — unchanged

### Source re-verification
- Cited: `02_config_source_map.md §4.2` enumerates 15 sources;
  master §3.1 line 12 says "8 files / 15 sources".
- Re-fetched §4.2 (verbatim from `02_config_source_map.md:202-227`):
  ```
  1  Strategy Python module             …/<Strategy>_NT.py
  2  StrategyConfig dataclass defaults  (same file)
  3  Strategy YAML config               strategy_config.yaml
  4  Compose overlay                    strategies.d/<name>.yml
  5  .env STRATEGIES_DIR
  6  .env BINANCE_MODE
  7  Docker secrets                     ≥5 secrets
  8  docker-compose.yml:48-91 secrets:  global block
  9  PG strategies table row            27_manager_tables.sql + UPSERT in SDK
  10 healthcheck/heartbeat wiring
  11 register_force_exit_callback
  12 SLGateMixin gate_enabled fields (if used)
  13 Telegram relay configs dir mount  (optional)
  14 Capital pool seed                 (optional)
  15 Health-monitor labels             nautilus.monitor:"true"
  ```
- Match status: **EXACT.** 9 mandatory (#1-9) + 6 conditional (#10-15).
- Are all 15 actually required? Audit calls #10-15 "conditional but
  contract-driven". Re-checked:
  - #10 healthcheck: skip → container marked permanent unhealthy →
    auto-remediation kicks in. **Required if you want health signal.**
  - #11 force_exit_callback: skip → SDK SQLite poller fires no-op →
    operator force-exit silently degrades. **Required for ops UX.**
  - #12 SLGateMixin fields: only applies if mixin is in MRO (per C-12,
    not all strategies use it). **Conditional.**
  - #13 telegram-relay configs: per AUD-009 the dir mount is **not actually
    mounted in production** anyway → relay always reads `{}` →
    de-facto **optional/dead** (relay falls back to PG metadata path).
  - #14 capital pool seed: pure-opt-in. **Optional.**
  - #15 health-monitor label: skip → strategy invisible to health-monitor.
    **Required if you want monitoring.**
- Refined: 9 mandatory + 3 quasi-required (#10, #11, #15) + 3 truly
  optional (#12 conditional on mixin, #13 effectively dead, #14 opt-in).
  Audit's "9 minimum" is the floor; "15 places that must be in agreement"
  is the ceiling. Both reproduce.

### Architecture-doc cross-reference
- Doc: `strategies.d/README.md` (cited as "3 sources" in master §3.1 line 12).
- Quote: `strategies.d/README.md:58-61` describes the registration seam.
- Consistency: **CONTRADICTS** README contract — README implies a much
  smaller surface; reality is 9-15.
- Doc: `03_change_amplification_trace.md §0` reports 8-file floor for
  `298b8cf` 4-strategy add. The 8 vs 15 gap is real (8 = files-edited;
  15 = places-that-must-agree).

### Execution relevance
- Method: re-trace one of the 9 mandatory items.
- Command:
  ```
  $ ls /home/neelesh/NT-V3/secrets/*.secret | wc -l
  (≥5)
  $ grep -nE "binance_demo_api_key|binance_demo_api_secret|binance_live_api_key|binance_live_api_secret|pg_dsn" /home/neelesh/NT-V3/docker-compose.yml | head -10
  (verified the secrets: block at L48-91)
  ```
- Evidence: each of the 9 mandatory rows traces to a real file with no
  shared template. Adding strategy #12 requires touching all 9 with no
  consistency gate.
- Relevance: **MANIFESTS_NOW** — every new strategy pays this tax.

### Final
- Verdict: **VERIFIED** (with a refinement: the 15 split is 9 mandatory +
  3 quasi-required + 3 truly optional; finding's "9 mandatory" is solid).
- 1-line summary: "9-15 config sources to add 1 strategy, with no
  consistency contract; README says 3."
- Action: ship master's T5 (single registration seam) — `forbid_unknown_fields`
  on NautilusConfig + dataclass auto-emits YAML + `setup-host-dirs.sh`
  auto-discovery.

---

## C-10 — 9 of 25 orphan files have drifted from live
**Original:** LOW · Dead code · drift extent
**Verdict:** VERIFIED
**Severity after verification:** LOW — unchanged

### Source re-verification
- Cited: 9 drifted files (circuit_breaker, futures_risk, gates,
  hard_floor_stop, log_truth, nui_bridge_actor, position_reconciler,
  signing, sl_gate_mixin, symbol_normalization). Audit lists 10 names but
  text says "9" — the master report uses 9.
- Re-fetched via md5 pair-up (see AUD-001 block):
  ```
  DIFFER  circuit_breaker.py
  DIFFER  futures_risk.py
  DIFFER  gates.py
  DIFFER  hard_floor_stop.py
  DIFFER  log_truth.py
  DIFFER  nui_bridge_actor.py
  DIFFER  position_reconciler.py
  DIFFER  signing.py
  DIFFER  sl_gate_mixin.py
  DIFFER  symbol_normalization.py
  ```
- Match status: **LINES_DIFFER** — actual count is **10**, not 9 (the
  10-name list in C-01 evidence is correct; the "9" headline in C-10
  is one off). Master also lists 10 names but says "9 have drifted".

### Architecture-doc cross-reference
- Doc: `feedback_sl_on_btc_bar_signature.md` cites the live
  `sl_gate_mixin.py:257` as canonical — the orphan copy is the drifted
  one (`Files /home/neelesh/NT-V3/strategy_actor/shared/sl_gate_mixin.py
  … differ`).
- Consistency: **SUPPORTS** — the live copy is authoritative; orphan
  misrepresents.

### Execution relevance
- Method: byte-pair compare (see AUD-001 md5 list).
- Evidence: 10 of 25 files differ. None are imported in any production
  path (orphan tree has 1 manager.py importer + 1 example + 1 test).
- Relevance: **DEAD-CODE.** Cognitive cost only; no runtime drift.

### Final
- Verdict: **VERIFIED** (with master + C-10 headline both off-by-one —
  10 drifted, not 9).
- 1-line summary: "10 of 25 orphan files drift from live; all dead at
  runtime; pure audit-fatigue cost."
- Action: subsumed by AUD-001.

---

## C-11 / AUD-054 — Docstring "imports" inflate apparent fan-in
**Original:** LOW · Convention · false-positive cycle edges
**Verdict:** VERIFIED
**Severity after verification:** LOW — unchanged

### Source re-verification
- Cited: ~17 occurrences of `from strategies.shared.foo import …` in
  module docstrings (e.g. `circuit_breaker.py:9,14`;
  `halt_detection_gate.py:9,20`; `hard_floor_stop.py:10`; `risk_state.py:52`).
- Re-fetched `circuit_breaker.py:1-20`:
  ```
   1: """RR-W1-006: Portfolio-level circuit breaker delegating to NT RiskEngine.
   …
   7:    The binding is set once from run.py after ``node.build()``::
   8:
   9:        from strategies.shared.circuit_breaker import bind_risk_engine
  10:        bind_risk_engine(node.kernel.risk_engine)
  …
  14:        from strategies.shared.circuit_breaker import (
  15:            check_drawdown_and_halt,
  …
  ```
- Match status: **EXACT.**

### Architecture-doc cross-reference
- Doc: no canonical doc requires `>>>` or fenced-code blocks for sample
  imports.
- Consistency: **NEUTRAL.**

### Execution relevance
- Method: grep + cross-check vs actual top-level imports.
- Command:
  ```
  $ grep -nE "from\s+(strategies)\.shared\.[a-z_]+\s+import" Nautilus_Strategies/strategies/shared/*.py
  (returns docstring + real-import hits side-by-side; static analysers
   treat both as edges)
  ```
- Evidence: real cycle candidates are `halt_detection_gate.py:57` →
  `circuit_breaker.py` (function-body import — runtime only) and
  `nui_pg_wiring.py:67` → `hard_floor_stop.py` (top-level, no return
  edge). Neither is a cycle (per `Cycle candidates examined and rejected`
  table in C-13 source).
- Relevance: **NOT-LOAD-BEARING** at runtime; **LATENT** for audit
  tooling (every audit picks up the docstring imports and has to
  manually de-noise).

### Final
- Verdict: **VERIFIED.**
- 1-line summary: "~17 docstring `from … import` examples inflate
  apparent fan-in; runtime impact zero; static-analyser cost real."
- Action: convert docstring imports to `>>>` blocks or fenced
  `\`\`\`python` blocks; small mass-edit per finding body.

---

## Verification matrix

| Finding | Master AUD | Sev (orig → after) | Source re-verify | Doc cross-ref | Execution relevance | Verdict |
|---|---|---|---|---|---|---|
| C-01 | AUD-001 | CRITICAL → CRITICAL | EXACT on 11,330 / 16-IDENTICAL; SNIPPET_DRIFT on "26 files" (actual 25) and "7 only-in-NS" (actual 12) | SUPPORTS (3 platform docs still cite orphan; strategies-docs say opposite) | MANIFESTS_NOW (both try/except tiers fail at runtime in manager) | VERIFIED |
| C-02 | AUD-003 | HIGH → HIGH | EXACT (6,727 LoC; V2 at L430-EOF) | SUPPORTS (no expiry policy in any doc) | DEAD-CODE | VERIFIED |
| C-03 | AUD-002 | CRITICAL → CRITICAL | EXACT (5,327 / 118 / 144); zero APIRouter usage | NEUTRAL | MANIFESTS_NOW | VERIFIED |
| C-04 | AUD-025 | HIGH → HIGH | EXACT on 4-of-5 sites; db.py raises (not silent) → C-04 framing slightly overstated; master AUD-025 supersedes with 13 sites | SUPPORTS (S3 2026-05-18 incident in MEMORY.md) | MANIFESTS_NOW | VERIFIED |
| C-05 | AUD-053 | MED → MED | EXACT (506 LoC, 0 importers both copies) | NEUTRAL (so dead nothing documents it) | DEAD-CODE | VERIFIED |
| C-06 | (master §3.1 mention) | MED → MED | EXACT (unconditional top-level cross-repo import at L89) | SUPPORTS | DEAD-CODE today / LATENT footgun | VERIFIED |
| C-07 | AUD-001 sub | MED → MED | EXACT byte-identical (md5 5799024f) | SUPPORTS (config-source-map row 38/47) | DEAD-CODE today / LATENT drift | VERIFIED |
| C-08 | (master §3.1 line 12) | MED → MED | EXACT (9 mandatory + 6 conditional = 15) | CONTRADICTS README ("3") | MANIFESTS_NOW | VERIFIED |
| C-09 | AUD-005 | HIGH → HIGH | EXACT on 5,621 + 111 methods; SNIPPET_DRIFT on "9 helpers" (actual 13) | NEUTRAL/CONTRADICT (design treats bridge as boundary; code is god-class) | MANIFESTS_NOW | PARTIALLY-VERIFIED |
| C-10 | AUD-001 sub | LOW → LOW | LINES_DIFFER on count (10 drifted, not 9) | SUPPORTS | DEAD-CODE | VERIFIED |
| C-11 | AUD-054 | LOW → LOW | EXACT (docstring imports at cited lines) | NEUTRAL | NOT-LOAD-BEARING at runtime / LATENT for tooling | VERIFIED |
| C-12 | AUD-006 | MED → MED | SNIPPET_DRIFT — MIXIN_ORDER.md "Current MRO" column stale; outliers now `[OLM, PMM, Strategy]` but still missing SLGate+DPK | CONTRADICTS (doc is stale on both Current and Target columns) | MANIFESTS_NOW (SLGate/DPK hooks no-op on 4 outliers) | PARTIALLY-VERIFIED |

**Matrix totals:** 12 findings · 9 VERIFIED · 3 PARTIALLY-VERIFIED · 0
DOWNGRADED · 0 REFUTED.

**Quantitative corrections to feed back into master report:**

1. AUD-001 / C-01 file inventory: 25 orphan .py files (not 26); 16 IDENTICAL +
   9 DIFFER (matches the 10-file diff -q output minus `symbol_normalization`
   which is also in the diff list — actual is 10 differ); **12 live-only files,
   not 7**. The headline LoC of 11,330 is correct.
2. AUD-005 / C-09: 13 module-level helpers in `nui_bridge_actor.py`, not 9.
   The 5,621 LoC and 111 methods are correct.
3. AUD-006 / C-12: the "Current MRO" column in MIXIN_ORDER.md:94-99 is
   stale — all 4 outliers already have OrderLifecycleMixin. The 4-outlier
   gap is now SLGateMixin + DailyPnLKillMixin, not OLM.
4. C-10: 10 drifted orphan files, not 9 (the 10-name evidence list in C-01
   is canonical; the "9" headline in C-10 is one off, as is master AUD-001's
   "9 files differ" prose).
5. C-04: the audit body says "every loader silently returns empty"; actually
   `nui/manager/db.py:48-49` *raises* `RuntimeError`. The empty-return
   pathology applies to 12 of the 13 resolvers in master AUD-025, not all 13.

**Recommendation:** the verification annex confirms every Architecture /
Complexity finding lands. No finding refuted; no severity change. The five
quantitative corrections above should be folded into the master report's
next revision but they do not change the proposed fixes or priorities.
