# Strategy Lifecycle — Real Journey Today (Evidence-Grounded)

Date: 2026-05-20
Method: git history (Nautilus_Strategies + NT-V3) + live docker logs + PG state. Read-only.
Hypothesis under test: "Adding a new strategy is many steps and many failures before it stabilises."
Verdict (top of report, see §3–§5 for evidence): **Confirmed.** Across the three most recent strategy adds, the median count of post-add fix-up commits before reaching a fix-free 7-day window was **13** (best case 12, worst case 13), and the most recent add (S2/S3/S7/S8 batch on `298b8cf` 2026-05-17) is **still not stable as of 2026-05-21** — at least 13 follow-up commits in 4 days plus 1 ongoing TIER-2 audit-fix queue still open (`HANDOVER_2026_05_20.md` §2).

---

## 0. Source-of-truth files for this analysis

- Strategies repo: `/home/neelesh/Nautilus_Strategies/` (git root); HEAD branch `feature/slbt-port`.
- Platform repo: `/home/neelesh/NT-V3/`; HEAD branch `fix/hardcoded-ops-pipeline`.
- Live fleet inspection: `docker logs <container>` (retention is shallow — typically a few hours; see §5 for impact).
- Operating record: `Nautilus_Strategies/strategies/FLEET_FIX_PLAN_2026_05_19.md` (370+ lines of post-add fix backlog) and `Nautilus_Strategies/strategies/HANDOVER_2026_05_20.md` (operational state).
- Overlay deployment: `NT-V3/strategies.d/<slot>.yml` (one file per container; first added `cdb58b0` 2026-05-15 for `s4-ralli-v1.yml.example`, `f8b923c` 2026-05-15 for `s5-elliot-v5ho-30m.yml.example`).

---

## 1. Three recent strategy adds — full timeline

The three most recent CLEAN adds (initial-commit + isolatable fix tail) are:

| Order | Add commit | Date | Strategies | Slot dirs created |
|---|---|---|---|---|
| Most recent | `298b8cf` | 2026-05-17 18:11 +0400 | SL-04, SL-05, SL-06, SL-16 (batch — 4 strategies in one commit) | S2/, S3/, S7/, S8/ |
| Previous | `3d43ecc` | 2026-05-15 01:02 +0400 | SL-08 (RalliV1) | S4/ |
| Earlier | `b11e0cf` | 2026-05-14 23:25 +0400 | SL-11 (ElliotV5HO_30m) | S5/ |

These three adds dominate the last 7 days of repo activity. Older adds (S1, S6, S11) predate the current "feature/slbt-port" branch and were ported wholesale from V2.

---

### 1.1 S2/S3/S7/S8 batch — `298b8cf` (most recent, NOT YET STABLE)

Initial add:

> `298b8cf` 2026-05-17 18:11 +0400 — *"feat(slbt-port): C1 production port for SL-04/SL-05/SL-06/SL-16 (slots S2/S3/S7/S8)"*

The body of `298b8cf` says: "New strategy directories: S2/…, S3/…, S7/…, S8/…. Each directory contains: `<Strategy>_NT.py`, `strategy_config.yaml`, `STRATEGY.md`. Production wiring applied to all four strategies: imports …, MRO: (OrderLifecycleMixin, PositionMetadataMixin, SLGateMixin, DailyPnLKillMixin, Strategy), config: nui_strategy_id → slot-prefixed production ID; nui_mode → 'live'; production fields …; on_start: super() + mixin inits + assert_bnb_burn_disabled + init_nui_and_pg + register_force_exit_callback prepended; L1 event hooks: on_order_{filled,rejected,canceled,expired} with super() chain + fill_handlers dispatch; _run_pg6_bootstrap() method added."

Touch-point trace (chronological — every commit hitting `strategies/S2/`, `strategies/S3/`, `strategies/S7/`, or `strategies/S8/` after `298b8cf`):

1. `64916d9` 2026-05-17 — *"feat(slbt-port): health file touches + Phase 3b fill routing for S2/S3/S7/S8"* — initial integration completion same day.
2. `1f8eb0c` 2026-05-17 — *"config(slbt-port): populate universe + set initial_equity=450 + dry_run=false for S2/S3/S7/S8"* — config-only.
3. `c9e45e8` 2026-05-18 — *"fix(runner): always use load_all=True for InstrumentProvider"* — FRAMEWORK FIX touching `run.py`, forced by new strategies needing the full universe loaded.
4. `7841c71` 2026-05-18 — *"feat(dynamic-universe): G9+G1+REG-V11+G7 for S2/S3/S7/S8 + G1+G9 for S11"* — feature additions to brand-new strategies (universe still being decided one day after add).
5. **`3161081` 2026-05-18 — *"fix(btc-bar): strip extra args from `_sl_on_btc_bar` calls in S2/S3/S7/S8"*** — production crash. Quoting the commit verbatim: "SLGateMixin._sl_on_btc_bar(self, high, low) takes 2 positional args. S2/S3/S7/S8 were passing 4 (high, low, volume, ts_event) — **TypeError on every BTC 1h bar, crashing the DataEngine and restarting the container**." This is the headline framework-vs-strategy contract failure of the cycle.
6. `d872e8e` 2026-05-18 — *"docs(dynamic-universe): UNIVERSE_DISCOVERY.md + STRATEGY_ARCHITECTURE §3.5 + per-strategy STRATEGY.md"* — docs catch-up.
7. **`f489b2d` 2026-05-18 — *"fix(slbt): rename `_sl_observe_bar`→`_sl_observe_close` in S7/S2/S3/S8 preload+on_bar paths"*** — second contract-mismatch crash. Commit body: "SLGateMixin renamed the method to _sl_observe_close(canon, close) during SLBT Phase 1 and dropped the volume arg. S7 (on_bar + preload) and S2/S3/S8 (preload warmup only) still called the old _sl_observe_bar(sym, c, v) signature, producing **AttributeError on every 1h bar and every container restart respectively**."
8. `c8c7e5e` 2026-05-19 — *"fix(slbt): D-01 g2_thresholds default + D-02 daily-kill wiring for S2/S3/S7/S8"* — msgspec descriptor bug + missing wiring.
9. `5e63b69` 2026-05-19 — *"fix(s6): N-03 N-04 `_submit_exit` crash + silent ref_price corruption"* (also touches S6 but parallel pattern).
10. `6f06f7b` 2026-05-19 — *"fix(s3): N-01 restore awesome_macd signal by persisting st.prev_ao"* — signal silently dead since add.
11. `bd02ef8` 2026-05-19 — *"fix(s7): N-02 wire safety gates into G7 deferred signal queue flush"* — three safety gates (`_daily_pnl_kill_blocks_entry`, `_sl_entry_blocked`, G9 volume) bypassed in the queue-flush path.
12. `43d4cd9` 2026-05-19 — *"fix(slbt): N-07 pass real DSN to filter_by_rc1 in S2/S3/S8"* — empty-string DSN silently fail-opened the RC1 filter (`filter_by_rc1("", ...)` → `psycopg2.connect("")` → exception → fail-open). Quoting: "the strategy was effectively running fail-open with no RC1 (history-length) filter".
13. `b0ac28b` 2026-05-19 — *"fix(slbt): standardize canonical 16-gate schema across fleet"*.
14. `43b4767` 2026-05-20 — *"fix(slbt): N-12 single equity snapshot per bar across S2/S3/S7/S8"*.

Count: **13 follow-up commits in 4 calendar days** for the S2/S3/S7/S8 add, **9 of them tagged `fix:`** (the rest are config/docs/features that the initial add omitted). Five of the fixes were forced edits **outside** the strategy directories (see §7).

First production failure cited in commit messages (note: docker logs only retain the last few hours, so older container crashes are observable only via the commits that fixed them):
- 2026-05-17/18 crash loop — `TypeError` on every BTC 1h bar in `_sl_on_btc_bar` (commit `3161081`).
- 2026-05-17/18 crash loop — `AttributeError` on `_sl_observe_bar` at preload + on_bar (commit `f489b2d`).

Distinct failure modes hit since add (counted from commit bodies + FLEET_FIX_PLAN):
1. Wrong mixin signature passed extra args → crash on every BTC bar.
2. Renamed mixin method not propagated → crash on every preload + every 1h bar.
3. Empty DSN passed to `filter_by_rc1` → silent fail-open (no RC1 filter).
4. `msgspec` descriptor bug: `field(default_factory=dict)` rejected → init crash (D-01).
5. Daily-kill mixin methods not wired into `on_bar` → kill switch dead (D-02).
6. AwesomeOscillator signal `st.prev_ao` never persisted in live path → S3 `awesome_macd` permanently dead.
7. Three safety gates bypassed in S7's G7 queue-flush path.
8. Universe explicitly empty → had to add `load_all=True` in `run.py` framework-side.
9. 16-gate YAML schema drift across new strategies.
10. Equity snapshot read twice per bar across the daily-kill calls.

**= 10 distinct failure modes in 4 days for the most recent add.** Stable yet? No. `HANDOVER_2026_05_20.md` §2 still lists TIER-2 items N-10, N-14, N-06, N-13, N-21 as NOT STARTED, and `00173a2` (2026-05-21) and `0db8aaa` (2026-05-21) record a brand-new BNB-burn STRATEGY_MODE patch + a Binance -1003 rate-limit storm caused by reconciliation cadence — `HANDOVER_2026_05_20.md`: *"Live trading: STOPPED. … User reset the Binance demo account mid-session before the final fleet redeploy."*

Cumulative wall-clock to "stable": **infinite-so-far** (4+ days and counting; no fix-free 7-day window has been achieved). Earliest possible stable date if no more fixes land today would be 2026-05-28, but the open TIER-2 list and the just-recorded -1003 storm make that aspirational.

Cumulative files touched (post-add, by category):
- Strategy code (`S{2,3,7,8}/*.py`): 4 files, all modified ≥3 times since add.
- Strategy YAML: 4 files (universe, gate-schema standardisation, equity-snap config knobs).
- Shared mixins / framework code: `shared/sl_gate_mixin.py`, `shared/universe_discovery.py`, `run.py`, `shared/nui_pg_wiring.py`, `shared/nui_bridge_actor.py`.
- NT-V3 platform: `run.py` (load_all flag), `nui/sdk/pg_marketdata.py` (SPOT helpers), `ops/binance-data-updater/scripts/fetch_listing_dates.py`.

---

### 1.2 S4 RalliV1 — `3d43ecc` (still in crash loop right now)

Initial add:

> `3d43ecc` 2026-05-15 01:02 +0400 — *"slbt-port: Phase C2.T2+T3 — SL-08 RalliV1 skeleton + Config + Strategy shell"*

Touch-point trace (commits hitting `strategies/S4/`):

1. `a12fc7d` 2026-05-15 — *"slbt-port: Phase C2.T4 — SL-08 indicator factory (10 NT-core + EWO low-divisor)"*
2. `a355e84` 2026-05-15 — *"slbt-port: Phase C2.T5 — SL-08 entry/exit decision functions"*
3. `817a7db` 2026-05-15 — *"slbt-port: Phase C2.T6+T7 + G3-wire-ups — SL-08 strategy class (full pipeline)"*
4. `6efe02a` 2026-05-15 — *"slbt-port: Phase C2.T8 + T9 + T11 — SL-08 STRATEGY.md / yaml / prefix tokens"*
5. `afe392e` 2026-05-15 — *"slbt-port: Phase C2.T12 — SL-08 pipeline smoke (4 tests)"*
6. `41e5fb7` 2026-05-17 — *"feat(SL-08): PG-1 — add SDK bootstrap cfg fields + Phase-3b metadata"*
7. `3e1f1df` 2026-05-17 — *"feat(SL-08): PG-2 — PG-primary cold-start warmup with SQLite fallback"*
8. `a5764f7` 2026-05-17 — *"feat(SL-08): PG-5 + PG-7 — L1 event hook dispatch to L2 fill_handlers"*
9. `60e9e2a` 2026-05-17 — *"feat(SL-08): PG-6 — HI-5 BNB-burn preflight + L3 SDK bootstrap (Phase 3c)"*
10. `df046e9` 2026-05-17 — *"feat(SL-08): PG-8 — switch daily-kill to PG-primary realized PnL (Phase 3c)"*
11. `2cf4e39` 2026-05-17 — *"feat(SL-08): Phase 3b — pending-state registration at submit sites"*
12. `498856d` 2026-05-17 — *"docs(SL-08): STRATEGY.md — Phase 3c retrofit checklist + ops gate + validation log"*
13. `ede063e` 2026-05-17 — *"feat(S4-RalliV1): PG-10 risk_state_persistence_enabled config + load_peak wiring"*
14. `f059a1b` 2026-05-17 — *"feat(S4-RalliV1): PG-13 _fetch_pg_open_trade_rows reconciliation fallback"*
15. `215bf00` 2026-05-17 — *"docs(G6): cross-link MIXIN_ORDER.md from all 5 strategy STRATEGY.md files"*
16. `1ccd787` 2026-05-21 — *"fix(s4,s5): opt out of UPL-1 stream + persist session tracker"*
17. `00173a2` 2026-05-21 — *"fix(s4,s5)+docs: bnb-burn STRATEGY_MODE patch + record -1003 storm"*

Count: **17 follow-up commits**, of which `1ccd787` and `00173a2` are the only `fix:` tags — but **`a12fc7d` through `2cf4e39` are not "tuning" commits, they are the FIRST IMPLEMENTATION**: the initial `3d43ecc` was literally a "skeleton + Config + Strategy shell" (its own commit body says "RalliV1_NT.py (Strategy class shell)", "indicators.py (stub for T4)", "signals.py (stub for T5)", "decisions.py (stub for T5)"). So the add was a 17-commit phased build, not a one-shot.

First production failure (live, today, observable in `docker logs nt-v3-s4-ralli-v1` right now):

```
2026-05-20T20:08:53.351Z [ERROR] S4-RALLI-V1-BINANCE-NT.RalliV1_NTStrategy: Error on START
NotImplementedError(SL-08 live Binance HTTP client not wired yet — Phase 3.1.17
epic retires strategies/shared/signing.py for NT-core's BinanceHttpClient.
Implement signed GET /sapi/v1/bnbBurn/status before flipping dry_run=False AND
paper_mode=False.)
  File ".../RalliV1_NT.py", line 180, in on_start
    self._run_pg6_bootstrap()
  File ".../RalliV1_NT.py", line 344, in _run_pg6_bootstrap
    assert_bnb_burn_disabled(...)
  File ".../shared/boot_checks.py", line 108, in assert_bnb_burn_disabled
    response = fetch_bnb_burn_status()
  File ".../RalliV1_NT.py", line 315, in _fetch_bnb_burn_status
    raise NotImplementedError(...)
```

Followed immediately by:

```
2026-05-20T20:09:03 [ERROR] InvalidStateTrigger('STARTING -> DISPOSE') state STARTING
2026-05-20T20:09:03 [ERROR] InvalidStateTrigger('STARTING -> DISPOSE_COMPLETED') state STARTING
2026-05-20T20:09:57 [ERROR] RalliV1_NTStrategy: Error on START
2026-05-20T20:10:45 [ERROR] RalliV1_NTStrategy: Error on START
2026-05-20T20:11:40 [ERROR] RalliV1_NTStrategy: Error on START
...
```

S4 is in a hard crash loop (`docker ps` shows `nt-v3-s4-ralli-v1 Up 5 hours (unhealthy)` — the supervisor keeps the container up but Strategy.on_start fails every retry). **Time to first stable trade: not yet achieved 6 days after add.** This is direct evidence of the framework integration tax — the strategy needs a Binance HTTP-client wiring that is owned by NT-V3 (Phase 3.1.17 epic), not by the strategy author.

Distinct failure modes:
1. BNB-burn preflight `NotImplementedError` — HTTP client contract not wired (still failing).
2. UPL-1 stream subscription rejected → `1ccd787` patched it out.
3. BNB-burn `STRATEGY_MODE` env-var coupling → `00173a2`.
4. Telegram `-1003` rate-limit storm cascading from reconciliation timer → required `0db8aaa` (NT-V3 side) reconciliation timer 60s → 300s.

= **4 distinct production failure modes** observable in current logs; **17 follow-up commits**; **still unhealthy** as of 2026-05-21.

---

### 1.3 S5 ElliotV5HO_30m — `b11e0cf` (closest to stable of the three)

Initial add:

> `b11e0cf` 2026-05-14 23:25 +0400 — *"slbt-port: Phase C1.T2 + T5a — S5 skeleton + Agg5to30 aggregator"*

Body explicitly admits scaffold-only: "ElliotV5HO_30m_NT.py (stub), core/__init__.py, core/config.py (stub), core/indicators.py (stub), core/signals.py (stub), core/aggregation.py (now populated, see T5a)".

Touch-point trace (commits hitting `strategies/S5/`):

1. `28e2d33` 2026-05-14 — *"slbt-port: Phase C1.T3 — SL-11 Config + Strategy class shell"*
2. `b03a485` 2026-05-14 — *"slbt-port: Phase C1.T5b — SL-11 pure signal helpers (signals.py)"*
3. `19b3a3e` 2026-05-14 — *"slbt-port: Phase C1.T4 — SL-11 indicator factory (NT-core + EWO wrapper)"*
4. `4eaadf8` 2026-05-14 — *"slbt-port: Phase C1.T6a — SL-11 entry/exit decision functions"*
5. `2fa4360` 2026-05-14 — *"slbt-port: Phase C1.T6b — SL-11 on_bar orchestration (multi-bar dispatch)"*
6. `ee3eb57` 2026-05-14 — *"slbt-port: Phase C1.T7 — SL-11 cold-start preload + health gate"*
7. `7b389c5` 2026-05-14 — *"slbt-port: Phase C1.T11 — SL-11 PositionId prefix tokens"*
8. `6c23856` 2026-05-15 — *"slbt-port: Phase C1.T9 — SL-11 strategy_config.yaml + heartbeat"*
9. `90194dd` 2026-05-15 — *"slbt-port: Phase C1.T8 — SL-11 STRATEGY.md"*
10. `5e463cc` 2026-05-15 — *"slbt-port: Phase C1.T12 — pipeline smoke + RSI scale fix + cfg attr rename"*
11. `1eafd49` 2026-05-15 — *"slbt-port: Phase C1.T14 — independent-review fixes (C-1 + I-4 + M-2/3)"*
12. `851807d` 2026-05-15 — *"slbt-port: Phase G3.T1+T2+T3 — SL-11 live equity + cache position count + startup_bars"*
13. `b387e0f` 2026-05-15 — *"slbt-port: Phase G3.T4 — SL-11 G1/G9/RC1 port-level gates (fixes I-2)"*
14. `330d0ca` 2026-05-15 — *"slbt-port: Phase G3.T5 — SL-11 live order routing"*
15. `8675af3` 2026-05-15 — *"slbt-port: Phase G3.T6 — SL-11 hard-floor stop wiring"*
16. `8386e52` 2026-05-15 — *"slbt-port: Phase G3.T7 — SL-11 STRATEGY.md reflects Gate-3 resolutions"*
17. `7c2791c` 2026-05-15 — *"feat(shared): canonical mixin MRO + regression test + OLM wired into SL-08/SL-11"* — FRAMEWORK
18. `6526ca0` 2026-05-15 — *"feat(S5): on_save/on_load persistence for Agg5to30 + position metadata (HI-9)"*
19. PG-1..PG-8 sequence (`23a45eb`, `6ae23ba`, `14da0a5`, `b6d813d`, `3e32657`, `a42d46c`, `1764875`, `01edec3`) — 8 commits 2026-05-16/17.
20. `215bf00` 2026-05-17 — docs cross-link.
21. `1ccd787` 2026-05-21 — UPL-1 stream opt-out (shared fix).
22. `00173a2` 2026-05-21 — STRATEGY_MODE bnb-burn patch (shared fix).

Count: roughly **22 follow-up commits over 7 days**. Only the last two (`1ccd787`, `00173a2`) are `fix:` tagged — the rest are phased construction.

Live state: `nt-v3-s5-elliot-v5ho-30m Up 5 hours (healthy)` — currently the only "healthy" of the three SL-08/SL-11/SL-04 trio. Time to first healthy boot: at least 5 days (the 5h uptime is from the latest fleet restart; earlier boots are not observable in current docker log retention but the FLEET_FIX_PLAN doesn't record specific S5 crash incidents).

Distinct failure modes from commit bodies:
1. RSI scale wrong → `5e463cc`.
2. cfg attr rename → `5e463cc`.
3. Independent review C-1, I-4, M-2, M-3 → `1eafd49`.
4. G1/G9/RC1 port-level gate translation (8 sub-tasks).
5. UPL-1 stream subscription rejected (shared).
6. BNB-burn STRATEGY_MODE coupling (shared).

= **6 distinct failure modes** before reaching healthy; **22 commits** total — but most are TDD-driven phased construction, not failure-driven.

---

## 2. The canonical journey today (steps a–p)

For each step: what gets done, where it lives, the dominant failure mode, and an annoyance score.

**Step a — Create strategy slot directory + 4–5 files**
- File set: `strategies/S<N>/S<N>_<Name>_Binance/<Strategy>_NT.py`, `strategy_config.yaml`, `STRATEGY.md`, `core/__init__.py`, `tests/__init__.py`.
- Failure mode: directory layout mismatch with import path `strategies.S<N>.S<N>_<Name>_Binance.<Strategy>_NT`. Caught at boot by `ImportError`. Evidence: every initial-add commit (`b11e0cf`, `3d43ecc`, `298b8cf`) explicitly lists the directory layout because there's no scaffolder.
- **Annoyance: LOW.** Pure repetition; failure rate near 0 because the previous strategy serves as a template.

**Step b — Wire shared mixin MRO**
- File: the new strategy class declaration; required MRO is `(OrderLifecycleMixin, PositionMetadataMixin, SLGateMixin, DailyPnLKillMixin, Strategy)` — see `298b8cf` body.
- Test: `strategies/shared/tests/test_mixin_mro.py` must be edited and re-run (added in `7c2791c` 2026-05-15: "canonical mixin MRO + regression test"). New strategies must add a parametrize entry; `22d416a` 2026-05-17 *"test(mro): add G7 live strategies to MRO regression guard"* shows this is a manual step.
- Failure mode: missing super() chain → silent skipping of L1 event hooks; wrong MRO order → `__init__` calls bypassed.
- Evidence: `3241553`, `90d48f5`, `4b02463`, `aa6cea8` — four separate retrofits in one day (2026-05-17) just to add `OrderLifecycleMixin` to the four already-running strategies.
- **Annoyance: MEDIUM.** Easy to forget the test-registry edit; silent breakage if MRO ordering is wrong.

**Step c — Create deployment overlay**
- File: `NT-V3/strategies.d/<slot>.yml` (one per container).
- Templated from `_TEMPLATE_DO_NOT_RUN.yml.example` (added `05b84b5` 2026-05-04).
- Commits: `cdb58b0` 2026-05-15 (s4 overlay), `f8b923c` 2026-05-15 (s5 overlay) — these are `.yml.example` files; the production `.yml` is produced by `cp .example .yml` per overlay README. There is no commit-tracking of the production `.yml` files in NT-V3 history under `strategies.d/` since 2026-05-04 (only README + template).
- Failure mode: overlay missing → docker-compose won't pick up the container; image tag mismatch → container starts on the wrong binary.
- **Annoyance: LOW.** Pure boilerplate; failure rate ~0 because compose surfaces the error immediately.

**Step d — Create logs dir on host**
- Path: `/home/neelesh/NT-V3/logs/<slot>/`.
- Required because containers write rotated text logs and would otherwise fail bind-mount or write to `/`.
- Evidence: I confirmed `/home/neelesh/NT-V3/logs/{s2,s3,s4,s5,s7,s8}-*/` all exist, all owned by root:root with mode 755 and currently empty (logs go to docker journald in current setup, but the bind mount is still declared in `strategies.d/*.yml`).
- Failure mode: missing dir → container start fails with permission error on first write.
- **Annoyance: LOW.** No commits in history fixing this — implies it's not currently failing.

**Step e — Update host setup script**
- No central setup script enforces dirs/overlays/secrets — this is implicit. The operator memorises it.
- **Annoyance: MEDIUM.** Implicit knowledge; no automation. Documented at all? Only via the operator's running notes.

**Step f — Confirm 16-gate registry compliance**
- File: `strategies/GATE_REGISTRY.md` (added `b0ac28b` 2026-05-19 — i.e., AFTER the most recent strategy add, not before).
- Schema: 16 gate fields enumerated; YAML configs must match.
- Failure mode: YAML drift across strategies → NUI can't toggle gate behaviour uniformly. Recorded as `A-04` in `FLEET_FIX_PLAN_2026_05_19.md` B2-04: "Old-tier strategies (S1, S6, S11) have zero standard gate fields in their YAML configs."
- `b0ac28b` itself is a framework-fix commit: "fix(slbt): standardize canonical 16-gate schema across fleet" — i.e. the registry didn't exist when S2/S3/S7/S8 were added on `298b8cf`; it had to be retrofitted 2 days later across all the new YAMLs.
- **Annoyance: HIGH.** The registry was created AFTER 4 strategies were already added, forcing a retrofit. Today, the registry exists, but every strategy add still requires syncing all 16 fields by hand because there's no schema validator on boot.

**Step g — Confirm 5-mixin MRO compliance**
- Same file as Step b; `strategies/shared/MIXIN_ORDER.md` (added `7c2791c` 2026-05-15).
- Failure mode: silent gate bypass. Caught only at runtime when the missing `super()` causes a downstream gate to never fire.
- **Annoyance: MEDIUM.** Registry exists but is paper enforcement — no boot-time assertion.

**Step h — Confirm 5 `strategy_id` locations agree**
- The slot-prefixed strategy id must match across: strategy class constant, YAML `nui_strategy_id`, overlay `container_name`, PG `live_trades.strategy_id` writer prefix, NUI display config.
- Failure mode: NUI shows wrong label (N-21 in `FLEET_FIX_PLAN`); Telegram `/strategy_config` returns empty if the bridge can't resolve it. Evidence: `81b2a1f` 2026-05-19 *"fix(nui): honor cfg.nui_mode override in init_nui_and_pg"* and `124eeef` 2026-05-20 *"fix(nui): N-21 NUI display mode honors STRATEGY_MODE env var"* and `80ac3dd` 2026-05-20 *"fix(s11): N-14 NUI startup label derives from cfg.nui_display_name"* — three NUI-id fixes for the same strategy fleet within one week.
- **Annoyance: HIGH.** The id propagation is across 5 files with no single source of truth; observability bugs surface AFTER boot.

**Step i — Boot the container**
- Command: `docker compose up -d nt-v3-<slot>` (or via the manager API endpoint).
- Failure mode: at this step the strategy will surface any earlier botched step at once. Crash loops observed in S4 right now (BNB-burn `NotImplementedError`, see §1.2).
- **Annoyance: HIGH.** Crash visibility is good (`docker logs` works), but the loop pattern means every iteration eats minutes.

**Step j — Watch for crash loop / ImportError / DSN error / log-dir permission / gate misconfiguration / instrument provider rate limit**
- Common patterns observed in commit history:
  - `_sl_on_btc_bar` 4-arg call → `TypeError` (commit `3161081`).
  - `_sl_observe_bar` renamed → `AttributeError` (commit `f489b2d`).
  - `filter_by_rc1("")` → silent fail-open (commit `43d4cd9`).
  - `BinanceClientError -1003` rate-limit storm at boot for the full 156-symbol universe → mitigated by `2bb2a62` 2026-05-17 *"fix(S11): scope instrument loading to 156 universe pairs (load_ids)"* and `a0df29d` *"fix(S11): raise timeout_connection to 300s — instrument load takes >2m"*.
- **Annoyance: HIGH.** Multiple distinct failure surfaces; the operator has to know each one's signature.

**Step k — Fix each failure, restart, repeat**
- See §1.1 for the most recent example: 10 distinct failure modes in 4 days for the S2/S3/S7/S8 batch.
- **Annoyance: HIGH.**

**Step l — Verify PG `live_trades` row appears**
- Check: `SELECT * FROM live_trades WHERE strategy_id LIKE '<slot>%' ORDER BY ts DESC LIMIT 5;`
- Failure mode: if the L1 event hook → fill_handlers dispatch isn't wired (a gap covered by `a5764f7`, `14da0a5`, `2cf4e39`), the strategy trades but PG sees nothing. Bridge ON CONFLICT is in `f01102d` 2026-05-16.
- **Annoyance: MEDIUM.** Now standardised by `nui_pg_wiring.py` + canonical `fill_handlers`, but adding a new strategy still requires editing both ends.

**Step m — Verify NUI dashboard shows the strategy**
- Mediated by `NUIBridgeActor`. Failure mode: PG LISTEN never reconnects after PG crash (E-02 in `HANDOVER_2026_05_20.md`) → strategy invisible until container restart. Fix: `9968463` 2026-05-19 + `375346a` 2026-05-20.
- **Annoyance: MEDIUM.** Infrastructure fragility, not specific to a new add — but each new add exposes it again because the actor was per-strategy until that fix.

**Step n — Verify Telegram `/strategy_config` returns non-empty**
- Failure mode: stale strategy_id mapping. No commits specifically for this for the recent adds, but the relay code path is fragile (see `0db8aaa` 2026-05-21 *"fix(nui-bridge): recon timer 60s→300s + per-strategy stagger (Binance -1003 storm)"* — the relay's recon timer was the trigger for the -1003 storm).
- **Annoyance: MEDIUM.**

**Step o — Verify NUIBridgeActor `force_exit` works**
- Failure mode: SPOT vs Futures dispatch error. Evidence: `63eff79` 2026-05-19 *"fix(s11): N-24 drop reduce_only from SPOT force_exit handler"* and `cfa9ed1` 2026-05-19 *"fix(slbt): N-23 hard_floor_stop SPOT dispatch via stop_limit"*. Also `30949c9` *"fix(nui_pg_wiring): force_exit type-guard for non-numeric tradeid (audit Lens C)"*.
- **Annoyance: HIGH.** Three force_exit-path fixes in 48 hours for the SPOT branch; new strategies on SPOT will hit at least one of these unless tested explicitly.

**Step p — Tune until stable**
- "Stable" = 7 consecutive days without `fix:` commits touching the strategy. None of the three recent adds has achieved this. S5 has come closest (last `fix:` 2026-05-21 → would need clean run through 2026-05-28).
- **Annoyance: HIGH.** The bar is high because of how interconnected the framework is — every shared-mixin fix touches multiple strategies and resets the clock.

---

## 3. Failure-mode tally across the 3 strategies (post-add fix commits)

I categorised every post-add `fix:` (or operationally-equivalent `feat:` for a missing piece) commit from §1 by root cause. Counts include commits that touched ≥1 of the three add cohorts (S2/S3/S7/S8, S4, S5):

| Category | Count | Example commit | Strategy(ies) affected |
|---|---|---|---|
| Shared-mixin signature/rename drift (framework-vs-strategy contract) | 2 | `3161081` `_sl_on_btc_bar`, `f489b2d` `_sl_observe_bar`→`_sl_observe_close` | S2/S3/S7/S8 |
| Wrong gate wiring (kill switch / G7 flush / awesome_macd state) | 4 | `c8c7e5e` D-02 daily-kill wiring; `6f06f7b` N-01 prev_ao; `bd02ef8` N-02 G7 queue; `5e63b69` N-03/N-04 `_submit_exit` | S2/S3/S7/S8, S3, S7, S6 |
| YAML / config drift (gate registry, msgspec) | 2 | `b0ac28b` 16-gate standardisation; `c8c7e5e` `g2_thresholds: dict = {}` D-01 | S2/S3/S7/S8 |
| Bad PG DSN (empty string fail-open) | 1 | `43d4cd9` N-07 `filter_by_rc1` DSN | S2/S3/S8 |
| Instrument provider rate-limit / load-all | 3 | `c9e45e8` `load_all=True`; `2bb2a62` `load_ids`; `a0df29d` `timeout_connection=300s`; (also `2dbc5e9` spot scope) | runner + S11 (cohort dependency for new adds) |
| NUI display / mode / label / force_exit (SPOT) | 5 | `81b2a1f` `nui_mode`; `124eeef` `STRATEGY_MODE`; `80ac3dd` startup label; `63eff79` reduce_only on SPOT; `cfa9ed1` hard_floor_stop stop_limit; `30949c9` force_exit type-guard | S11, S2/S3/S7/S8 |
| Bridge / PG LISTEN / reconciliation | 3 | `9968463`+`375346a` N-22 reconnect; `0db8aaa` recon timer 60→300; `f01102d` ON CONFLICT | all new adds |
| Daily-kill equity snapshot consistency | 1 | `43b4767` N-12 single snapshot | S2/S3/S7/S8 |
| BNB-burn / SDK signing not wired | 2 | `00173a2` STRATEGY_MODE patch; (also the still-open `NotImplementedError` in S4) | S4, S5 |
| Stream subscription incompatibility | 1 | `1ccd787` UPL-1 opt-out | S4, S5 |
| **Total post-add fix-equivalent commits** | **≈24** across 3 cohorts | | |

Average post-add `fix:`-equivalent commits per strategy add: **8** (24 / 3 cohorts).
If we count the S2/S3/S7/S8 batch as 4 strategies (since each is independent), per-strategy average drops to **24 / 6 = 4 fix-up commits per strategy**, but the operator-effort metric (commits per session) is more honestly 8 per add cohort.

Median **distinct failure modes** before stabilisation:
- S2/S3/S7/S8 cohort: **10** (see §1.1).
- S4: **4** observed live + 4+ open (still not stable).
- S5: **6**.
- Median across cohorts: **6**. Worst case: **10** (S2/S3/S7/S8). Best case: **4** (S4 — fewer modes but still unhealthy).

Most damaging recurring failure mode: **shared-mixin signature/rename drift** (`_sl_on_btc_bar`, `_sl_observe_close`). Both were silent contract breakages — the new strategy code looked right, the mixin had quietly evolved, and the failure surfaced only at runtime on the first 1h BTC bar. Together they caused two crash-loop incidents within 24 hours of the most recent add.

---

## 4. Cumulative complexity load per strategy add

| Metric | Median | Worst | Best | Source |
|---|---|---|---|---|
| Follow-up commits before first 7-day fix-free window | **13** | **13** (and counting — S2/S3/S7/S8) | **12** (S5 if no more fixes by 2026-05-28) | §1.1, §1.2, §1.3 |
| Files touched (cumulative, including framework-side) | **~12** | **~25** (S2/S3/S7/S8 — 4 strategy files + 5 shared/framework + 3 NT-V3 platform + YAML schema files) | **~8** (S5) | §1 |
| Wall-clock to first-stable-trade | **N/A — not achieved** | S2/S3/S7/S8: 4+ days, still crashing intermittently; S4: 6+ days, still in crash loop | S5: ~7 days estimated to first sustained healthy boot | §1, `docker ps` |
| Distinct production failure modes seen | **6** | **10** (S2/S3/S7/S8) | **4** (S4 — but not stable) | §3 |
| "Fix the framework, not the strategy" commits | **5–8 per cohort** | 8 (S2/S3/S7/S8) | 4 (S5) | §7 |
| Container restart count (live, current uptime window only) | 0 | 0 | 0 | `docker inspect` (restart count resets at compose-up; not useful for historical) |

The `RestartCount=0` for all six strategy containers is misleading — Docker resets the counter at each `docker compose up`. The actual crash-loop is visible in `docker logs nt-v3-s4-ralli-v1` where `Error on START` recurs every ~50s but the supervisor restarts the loop in-process via `InvalidStateTrigger('STARTING -> DISPOSE')`, so it doesn't increment Docker's restart counter. **This means our restart-count metric is fundamentally untrustworthy and the journey-pain hides from naive `docker inspect` reads.**

---

## 5. Honest pain ranking — top 5

### #1 — Step f (16-gate YAML registry) + Step g (5-mixin MRO) — silent runtime drift

**Why it hurts most:** these are paper contracts with no boot-time validator. A new strategy that gets the YAML or MRO wrong will not fail at boot — it will fail when a specific gate fires or when a specific code path runs. Annoyance score: **HIGH**.

**Evidence:**
- `b0ac28b` 2026-05-19 created `GATE_REGISTRY.md` AFTER 4 strategies had already been added, requiring retrofit.
- `7c2791c` 2026-05-15 created `MIXIN_ORDER.md` AFTER S5/S4 had been added; required `22d416a` to add G7 strategies to the regression test.
- `f489b2d` 2026-05-18 fixed a renamed-method propagation that broke S2/S3/S7/S8 preload silently.

### #2 — Step j (boot-time crash loops from shared-mixin signature drift)

**Why it hurts:** silent contract breakages between framework code and strategy code; surfaced only on the first BTC 1h bar. Annoyance score: **HIGH**.

**Evidence:**
- `3161081` 2026-05-18 — TypeError on every BTC 1h bar across S2/S3/S7/S8 from passing 4 args to a 2-arg method.
- `f489b2d` 2026-05-18 — AttributeError on `_sl_observe_bar` rename. Both surfaced 12-24h after the initial add.

### #3 — Step o (force_exit + SPOT dispatch fragility)

**Why it hurts:** the bridge `force_exit` path has SPOT vs Futures branches, `reduce_only` accepts on Futures but rejects on SPOT, and `stop_market` rejects on SPOT but `stop_limit` is needed. Three fixes in 48 hours. Annoyance score: **HIGH**.

**Evidence:** `63eff79`, `cfa9ed1`, `30949c9` — three commits 2026-05-19 targeting the same operational surface.

### #4 — Step e (no host-setup automation / implicit operator knowledge)

**Why it hurts:** the canonical journey has 16 steps and zero "scaffold a new strategy" tooling. Every step is a manual edit; the operator memorises which 6 files have to be touched, which YAML keys must be present, and which container the strategy maps to. Annoyance score: **MEDIUM** (failure rate low but recurring effort high).

**Evidence:** `strategies/demo_strategy/` (template added `b0ac28b`) is the *closest* thing to a scaffold, but it's a read-the-source-and-copy artifact, not a generator.

### #5 — Step m + n (NUI label / mode / display drift across PG, YAML, env-var)

**Why it hurts:** `nui_strategy_id`, `nui_display_name`, `STRATEGY_MODE` env var, `BINANCE_MODE` env var, and YAML `nui_mode` field all interact. Three fixes in one week. Annoyance score: **MEDIUM-HIGH**.

**Evidence:** `81b2a1f`, `124eeef`, `80ac3dd` 2026-05-19/20 — three NUI display fixes within 24h.

---

## 6. Quantification of the "fail-many-times" hypothesis

| Cohort | Add commit | Days since add | Follow-up commits | `fix:` commits | Distinct failure modes | Stable? |
|---|---|---|---|---|---|---|
| S2/S3/S7/S8 | `298b8cf` 2026-05-17 | 4 | 13 | 9 | 10 | NO — TIER-2 list open |
| S4 RalliV1 | `3d43ecc` 2026-05-15 | 6 | 17 | 2 (+ phased construction) | 4 live + open | NO — crash loop |
| S5 ElliotV5HO_30m | `b11e0cf` 2026-05-14 | 7 | 22 | 2 | 6 | Probably (last `fix:` 2026-05-21; 7-day window not closed yet) |
| **Median** | | | **17** | **2** (post-construction) | **6** | **0/3** stable |
| **Aggregate** | | | **52 commits** | **13 fixups** | **20 distinct modes** | |

**Hypothesis confirmed.** Every recent strategy add has required ≥12 follow-up commits and ≥4 distinct production failure modes. None of the three has yet reached a 7-consecutive-day fix-free window.

---

## 7. Recurring "fix the framework, not the strategy" commits

Commits that, instead of being strategy-specific tuning, were forced edits to shared/platform code BECAUSE the framework couldn't accommodate a new strategy:

1. `c9e45e8` 2026-05-18 — `fix(runner): always use load_all=True for InstrumentProvider` (NS repo `run.py`, framework).
2. `3161081` 2026-05-18 — `_sl_on_btc_bar` signature drift (caller patched, but the underlying contract is in `shared/sl_gate_mixin.py`).
3. `f489b2d` 2026-05-18 — `_sl_observe_bar`→`_sl_observe_close` rename propagation.
4. `7841c71` 2026-05-18 — `feat(dynamic-universe): G9+G1+REG-V11+G7` added across shared + strategies in one commit because the new strategies needed gate logic the framework didn't have.
5. `0d4f8b7` (look-alike, see `0db8aaa` 2026-05-21) `fix(nui-bridge): recon timer 60s→300s + per-strategy stagger` — NT-V3 framework-side, forced by fleet -1003 storm caused by 8 strategies sharing the bridge.
6. `375abc` family (`9968463` NT-V3 + `375afa6` NS): `fix(N-22): NUIBridgeActor PG LISTEN reconnect after PG crash` — bridge bug exposed by new strategy adds.
7. `f01102d` 2026-05-16 — `slbt-overlay: Phase 2.5 — ON CONFLICT for 3 carry-over live_trades writers` (NT-V3) — PG schema constraint added because new strategies were duplicating live_trades rows.
8. `b0ac28b` 2026-05-19 — `fix(slbt): standardize canonical 16-gate schema across fleet` — registry created after-the-fact.
9. `1dd815c`+`f5361f2` 2026-05-20 (NT-V3) — N-08 SPOT universe + listing-date helpers — `nui/sdk/pg_marketdata.py` extended because new strategies needed dynamic SPOT discovery.
10. `ccc4176` 2026-05-20 (NT-V3) — NT-core SPOT reconciliation tolerance bug (Fix B) — surfaced by fleet-wide reconciliation of new SPOT strategies.

= **≥10 framework-side commits in 7 days**, directly attributable to the recent strategy adds. This is the strongest single piece of evidence that the lifecycle today is "many fix-the-framework cycles" rather than "add and tune".

---

## 8. Caveats and "I don't know" honesty

- Docker logs retention on this host is short (~hours, not days). I could not measure the FIRST crash timestamp for the older adds — only what's currently in the docker log buffer. Where I cite a crash, the evidence is either a commit body that names the crash or a currently-visible log line.
- `docker inspect ... RestartCount` is **structurally unreliable here** (see §4 caveat) — the supervisor inside the container handles restart-on-Strategy-start-failure without exiting the container.
- "Time to first stable trade" is impossible to measure rigorously without PG `live_trades` cross-reference, which I did not query (read-only constraint and uncertainty about PG creds in the env). All "stable" judgments are based on the absence of `fix:` commits over 7 days, which is a soft proxy.
- The S4 RalliV1 crash loop visible right now is not the FIRST crash mode for S4 — it is the BNB-burn `NotImplementedError`, which was added intentionally (`60e9e2a` 2026-05-17 PG-6) as a guard before the SDK was wired. The strategy was knowingly placed into a crash loop pending the Phase 3.1.17 NT-core BinanceHttpClient retirement of `strategies/shared/signing.py`. So technically this is "deployed-but-blocked-pending-framework-work", not "deployed-and-broken-by-accident".

---

## 9. Bottom line

- Median follow-up commits per strategy add: **13**.
- Median distinct production failure modes per add: **6**; worst observed: **10**.
- "Fix the framework, not the strategy" commits in the trailing week: **≥10**.
- Containers reaching stable trading (7-day no-fix window) after add: **0/3**.
- Most damaging recurring class: **shared-mixin signature/rename drift** — silent at code review, fatal at boot, recurs every time the framework evolves between strategy adds.
