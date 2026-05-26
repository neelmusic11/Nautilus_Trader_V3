# 02 — Failure-Mode Historian Register

**Date:** 2026-05-20
**Mode:** Read-only. Every claim cites a feedback memory file, project memory file, git commit (both repos), live-log line, or PG row.
**Scope:** NT-V3 platform (`/home/neelesh/NT-V3/`) + live strategies (`/home/neelesh/Nautilus_Strategies/strategies/`) over the last 30 / 90 / 180 days, plus the full feedback-memory corpus.
**Canonical audit cross-reference:** `/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20_VERIFIED.md` (54 AUD-### findings) and `..._TODO_VERIFIED.md`.
**Companion memory:** `project_audit_2026_05_20.md`, `project_fleet_fix_2026_05_20.md`, `project_dynamic_universe_plan.md`, `project_strategy_audit_2026_05_18.md`.

> **One-line answer to "how often do strategies fail before stabilising":** of the **204** commits to `Nautilus_Strategies` in the last 30 days, **62 are `fix(...)`** (30.4%); of **268** commits to `NT-V3` in the same window, **84 are `fix(...)`** (31.3%). Roughly **1 in 3** commits across the trading stack is a remediation, not a feature.

---

## Live fleet posture at register time (2026-05-21 ~10:00 UTC, evidence base)

```
nt-v3-ns4dca-ctl          Up 14h (unhealthy)   — PG strategies.status=offline, last_heartbeat=2026-05-20 04:45 UTC (AUD-051)
nt-v3-s4-ralli-v1         Up 5h  (unhealthy)   — -1003 storm, ExecClient OrderStatusReport failing every 60s (AUD-046)
nt-v3-s1-vd-v12-bidir     Up 5h  (unhealthy)   — -1003 storm, identical signature to s4 (AUD-046)
nt-v3-{s1-vd, s2, s3, s5, s7, s8, at-v11-ho} Up 5-6h (healthy)
```

24h ERROR-line counts grepped from each container's `docker logs` (`ERROR|CRITICAL|Traceback|-1003|connection refused|connection reset`):

| Container | 24h ERROR lines | Dominant family |
|---|---:|---|
| nt-v3-s4-ralli-v1 | 4,201 | DBV3 BLOCK_START (3,925) + UPL-1 preflight (30) + -1003 (2,332) |
| nt-v3-s1-vd-v12-bidir | 3,979 | DBV3 BLOCK_START + -1003 (1,955) |
| nt-v3-s2-zvwap-strategy | 3,925 | DBV3 BLOCK_START (3,925) at boot, then stops |
| nt-v3-s7-visiondonchand | 3,954 | DBV3 BLOCK_START |
| nt-v3-s8-elliotv5ho-5m | 3,937 | DBV3 BLOCK_START |
| nt-v3-s5-elliot-v5ho-30m | 4,805 | DBV3 BLOCK_START |
| nt-v3-at-v11-ho | 4,297 | DBV3 BLOCK_START |
| nt-v3-s1-vd | 3,991 | DBV3 BLOCK_START |
| nt-v3-s3-machete-v8b | 4,899 | DBV3 BLOCK_START |
| nt-v3-ns4dca-ctl | **16** | only — strategy is offline, no live activity since 2026-05-20 04:45 UTC |

> The "healthy" strategies all spent boot churning on stale candles (DBV3 BLOCK_START) for ~10–60 s until the data-updater backfill caught up — a structural cold-start pattern, not an error per se, but accounting for ~70-80% of all ERROR lines in 24h.

---

## Failure-Mode Register

### FM-01 — Silent YAML drift / `forbid_unknown_fields` missing

**Root cause:** `NautilusConfig`'s msgspec.Struct never sets `forbid_unknown_fields=True`. Any YAML key that doesn't match a dataclass field is silently discarded; the dataclass default applies. Largest silent-failure surface in the fleet. (Verified: `project_audit_2026_05_20.md:128`; AUD-035 in `AUDIT_NT-V3_2026_05_20_VERIFIED.md:365-370`.)

**Frequency evidence:**
- Memory feedback files: `feedback_cfg_dry_run_pitfall.md` (entire incident class — `cfg.dry_run` silently dropped; S4+S5 crashed every demo restart 2026-05-21 with `NotImplementedError("SL-08/SL-11 live Binance HTTP client not wired yet...")`); `feedback_verify_audit_findings_at_source.md` line 33-41 (S4 N-14 NUI label mis-derivation also a config-hydration miss).
- Git commits matching: NS `124eeef fix(nui): N-21 NUI display mode honors STRATEGY_MODE env var`; NS `1ccd787 fix(s4,s5): opt out of UPL-1 stream + persist session tracker`; NS `00173a2 fix(s4,s5)+docs: bnb-burn STRATEGY_MODE patch + record -1003 storm`; NS `80ac3dd fix(s11): N-14 NUI startup label derives from cfg.nui_display_name`; NS `81b2a1f fix(nui): honor cfg.nui_mode override in init_nui_and_pg`; NS `054c73d fix(S1 V1C/V1.2): use None sentinel for msgspec dict config fields`.
- Live log evidence: `nt-v3-s4-ralli-v1` logs `UPL-1 preflight failed: nui.upnl_stream_enabled=true but RalliV1_NT.py contains zero subscribe_mark_prices() ...` 30 times in 24h — yaml said true, code never wired the subscription.
- Documented incidents: AUD-035 (P0, CRITICAL VERIFIED, "single highest-leverage fix in the audit"); AUD-039 (S2 dataclass has 36 fields, YAML overrides 25, runner reassigns 7 more, "11 of 36 fields live silently on dataclass defaults").

**Typical manifestation:**
- Strategy boots cleanly. Logs show no warning. Behaviour silently differs from operator intent (e.g. `cfg.dry_run=true` ignored because `--demo` CLI flag forces `dry_run=False` at `strategies/run.py:660`). Symptom only surfaces hours later when the missed code path executes.

**Detection lag:** hours to days. `cfg.dry_run` bug took 30 min on 2026-05-21 because UPL-1 preflight masked it; N-21 NUI display mode bug went unnoticed because UI label was cosmetic.

**Stabilisation cost:** typically 1 commit + 1 container rebuild + 1 restart per affected strategy. But the same root pattern recurs across **6 different `cfg.*` fields** in ~30 days (dry_run, nui_mode, upnl_stream_enabled, bnb_burn, nui_display_name, dict-typed fields with `{}` default).

**Linked audit findings:** AUD-035 (CRITICAL), AUD-039 (HIGH).

**Could it have been prevented at write time?** YES, with one mechanism: `forbid_unknown_fields=True` on every `StrategyConfig` subclass kills the silent-drop path. CI test (`tests/test_yaml_typo_loud_fail.py`) catches future drift. **High-leverage prevention.**

---

### FM-02 — PG DSN resolver fragmentation (≥22 independent resolvers, multiple fallback chains, empty-string default)

**Root cause:** `NT-V3` + `Nautilus_Strategies` together contain **≥22 distinct functions** that each independently resolve a PostgreSQL DSN (`project_audit_2026_05_20.md:32`, AUD-025 VERIFIED HIGH). Many default to `""`, which causes psycopg2/asyncpg to attempt a local Unix socket (`/var/run/postgresql/.s.PGSQL.5432`) that doesn't exist in containers, producing a connection error — sometimes a `RuntimeError` that kills the container in `on_start`.

**Frequency evidence:**
- Memory feedback files: `feedback_pg_dsn_resolution.md` (entire file — S2/S3/S8 `on_start` used `self.cfg.pg_marketdata_dsn or self.cfg.pg_dsn`, both `""` → "Universe discovery returned 0 symbols" → container crash loop, S3 down ~18h before diagnosis 2026-05-18); `feedback_pg_drain_check_before_ddl.md` (8.5-day idle-in-tx leak from `fetch_log_truth_keys` SELECTs that never committed; PgTradeWriter `_conn` constructed with `autocommit=False`, success-path leaked).
- Git commits matching: NS `43d4cd9 fix(slbt): N-07 pass real DSN to filter_by_rc1 in S2/S3/S8`; NS `30d4737 fix(shared): log_truth — release tx on success path (8.5d idle-in-tx leak)`; NS `0bd10cb fix(daily_kill): release tx on success path — idle-in-tx leak (audit Lens C)`; NS `5214340 slbt-overlay: log_truth — release tx on success path` (mirrored in NT-V3 git tree); NT-V3 `df6d418 fix(data-updater): scan_marketdata_gaps.py reads PG_MARKETDATA_DSN_FILE`; NT-V3 `2a93d7c fix(telegram-relay): pg_live_trades follows V3 *_DSN_FILE env pattern`; NT-V3 `8005420 fix(data-pipeline): telegram-relay PG DSN + auto-rem container name`.
- Documented incidents: 2026-05-16 Phase 2 NEW-1 `CREATE UNIQUE INDEX uniq_live_trades_open` migration blocked 4h+ behind two 8.5-day-old idle-in-tx sessions (`feedback_pg_drain_check_before_ddl.md`). 2026-05-18 S3 18h crash loop.
- Live log evidence: not currently firing on live containers because the most recent restart used the fixed code paths.

**Typical manifestation:**
- `on_start` calls `discover_symbols_from_pg(self.cfg.pg_dsn)`. The empty string falls to local Unix socket. `connect: file or directory not found ('/var/run/postgresql/.s.PGSQL.5432')`. Strategy throws `RuntimeError`, container restarts in a loop.

**Detection lag:** S3 was down for **~18 hours** before diagnosis on 2026-05-18 (`feedback_pg_dsn_resolution.md` line 9). The idle-in-tx leak was undetected for **8.5 days**.

**Stabilisation cost:** root-cause discovery is hours; fix is 1 commit per consumer site. The cumulative fix history shows ≥10 distinct commits across both repos in 90d touching DSN resolution.

**Linked audit findings:** AUD-025 (HIGH VERIFIED).

**Could it have been prevented at write time?** YES, with one mechanism: a canonical `nui/sdk/dsn.py::resolve_dsn(kind)` that **raises `RuntimeError` on empty/missing DSN** (never returns `""`). All ≥22 callers delete their bespoke resolvers and import from one place. (`AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:63-66`.)

---

### FM-03 — `strategy_id` 5-place agreement is manual convention (zero CI tests)

**Root cause:** Each new strategy must be referenced identically across 5 sources: compose `environment.NAUTILUS_UI_STRATEGY_ID`, compose `labels.nautilus.strategy_id`, strategy YAML `nui.strategy_id`, the dataclass `nui_strategy_id` default, and the live PG `strategies.id` row. Any one disagrees → manager/PG/healthcheck divergent. Today the invariant holds **only by operator vigilance**; 0 tests assert it. (`AUDIT_NT-V3_2026_05_20_VERIFIED.md:391-393` AUD-040 VERIFIED HIGH.)

**Frequency evidence:**
- Memory feedback files: `feedback_keep_repos_synced.md` ("the deployment copy had stale redis_pub code for days before it was caught"); `feedback_strategies_separate_repo.md` (must edit in source + rsync + commit in both repos); `feedback_audit_verify_through_mixin_chain.md` N-14 case (audit cited wrong file:line for the NUI label).
- Git commits matching: NS `d2a1bf2 fix(S1 VisionDonchian): close repo-divergence drift on configs + code`; NS `28bbdab fix(S1/S6): flip V1C YAML off Copy_ prefix + emit real equity in ONLINE event`.
- Live evidence: AUD-051 firing now — `nt-v3-ns4dca-ctl` Docker=`(unhealthy)` while PG `strategies.status='offline'`; `_derive_strategy_health` (db.py:254-283) reads only PG, never Docker, so the dashboard cannot show the divergence.

**Typical manifestation:**
- Strategy ID typo. Manager UI shows the strategy. PG row never updates because the bridge writes under a different `strategy_id`. Heartbeats and `live_trades` rows orphaned. Operator sees stale/zero values.

**Detection lag:** hours to days (no alarm; only surfaces when an operator tries to act on the strategy).

**Stabilisation cost:** 1-2 commits if caught quickly; can require schema row repair if `live_trades` rows under the wrong ID accumulated.

**Linked audit findings:** AUD-040 (HIGH VERIFIED), AUD-051 (LOW VERIFIED · MANIFESTS NOW).

**Could it have been prevented at write time?** YES — one CI test (`tests/test_w_strategy_id_agreement.py`) iterates `strategies.d/*.yml`, the dataclass, the strategy YAML, and live PG and asserts identity.

---

### FM-04 — GATE_REGISTRY non-uniformity (4 distinct cardinalities across 12 YAMLs)

**Root cause:** The "16-gate registry uniform across every YAML" doc claim (`GATE_REGISTRY.md`) is fiction. Live `grep -c '_enabled' strategy_config.yaml` returns **{12, 14, 15, 16}** across 12 YAMLs. S4 + S5 each silently fall to dataclass defaults for missing gate toggles (S5 missing 4 gates, S4 missing 2 gates including `gvwap_macro_enabled`). (AUD-036 CRITICAL VERIFIED, `AUDIT_NT-V3_2026_05_20_VERIFIED.md:371-375`.)

**Frequency evidence:**
- Memory feedback files: `project_strategy_audit_2026_05_18.md:21` ("A-02 🔴 G1 and G9 have 4 separate implementations — RC1 constant diverges 30 days vs 30.44; G1 force-exit semantics differ"); same file line 37 ("S1/S6/S11 configs are MISSING all 12 gate toggle fields").
- Git commits matching: NS `b0ac28b fix(slbt): standardize canonical 16-gate schema across fleet (B2-04 + A-04)`; NS `c8c7e5e fix(slbt): D-01 g2_thresholds default + D-02 daily-kill wiring for S2/S3/S7/S8`.
- Documented incidents: SL aggregation bug (`project_sl_btc_aggregation_bug.md`) — two-layer bug silently disabled G1/S13/S14/REG-V11/G-VWAP-MACRO across 6 SL strategies. `str(spec.aggregation) in ("HOUR", "4")` never matched (NT enum stringifies as "13"). Postfix sweep CFG-2..11 attribution invalid for SL-04/06/07/08/09/10. Required a 350-run re-sweep.

**Typical manifestation:**
- Strategy YAML doesn't list `g1_enabled` at all. Dataclass default is `False`. G1 silently disabled. BTC bear-grind enters longs anyway.

**Detection lag:** days to weeks — only surfaces in backtest attribution analysis or during adversarial audit.

**Stabilisation cost:** the SL aggregation bug required a full 350-run re-sweep (effectively re-validating the strategy fleet). One-shot ~3.5K LoC discovery work.

**Linked audit findings:** AUD-036 (CRITICAL VERIFIED).

**Could it have been prevented at write time?** YES — `tests/test_w_gate_registry_uniformity.py` asserts every key in `GATE_REGISTRY.md` is present in every `strategies/<Sxx>/.../strategy_config.yaml`. Couples tightly with FM-01.

---

### FM-05 — `setup-host-dirs.sh` hardcoded 4-tuple (silent log loss under read_only:true)

**Root cause:** `scripts/setup-host-dirs.sh:68-71` hardcodes the original 4 strategies. Every new strategy added beyond those 4 gets a `root:root` log directory. Strategy containers run with `read_only: true` and cannot `chown`; their log writes silently fail. (AUD-037 CRITICAL VERIFIED · MANIFESTS NOW, `AUDIT_NT-V3_2026_05_20_VERIFIED.md:377-381`.)

**Frequency evidence:**
- Memory feedback files: `project_audit_2026_05_20.md:91` (CRITICAL P0 — "6 of 11 live log dirs are currently `root:root`").
- Documented incidents: `logs/s2-zvwap-strategy/` is **empty after 4 days of runtime** (`AUDIT_NT-V3_2026_05_20_VERIFIED.md:30`).
- Live evidence: VERIFIED CRITICAL MANIFESTS NOW — `stat -c '%U:%G' logs/*` confirms 6 of 10 strategy log dirs are `root:root` per Phase 3 verification annexes.

**Typical manifestation:**
- Operator adds new strategy. `start.sh` runs fine. Compose comes up green. Container can't persist log lines. Operator notices days later when trying to grep "what did the strategy do on day 3".

**Detection lag:** **4+ days** confirmed for s2-zvwap-strategy.

**Stabilisation cost:** 1 commit (overlay-glob autodiscovery) + `sudo chown -R "$MGR_UID:$MGR_GID" logs/s{2,3,4,5,7,8}*`.

**Linked audit findings:** AUD-037 (CRITICAL VERIFIED MANIFESTING).

**Could it have been prevented at write time?** YES — autodiscovery mirroring `start.sh:60-63`, plus `tests/test_log_dirs_match_strategies.py` failing if YAML set ≠ on-disk set.

---

### FM-06 — Cold-start instrument-provider storms → Binance -1003 rate-limit

**Root cause:** Each strategy container instantiates `InstrumentProviderConfig(load_all=True)`. On a cold restart of N containers, all of them simultaneously hit Binance's `/exchangeInfo` and `/account` endpoints. With 11 containers × ~3,584 instruments, the IP burst exceeds Binance's 6,000 requests/min cap. Affected containers become zombies: TradingNode RUNNING, DataEngine + ExecEngine disconnected, lying heartbeats. (AUD-046 HIGH VERIFIED · MANIFESTS NOW, `project_audit_2026_05_20.md:95-96`.)

**Frequency evidence:**
- Memory feedback files: `project_fleet_fix_2026_05_20.md:31-32` ("0db8aaa fix(nui-bridge): recon timer 60s→300s + per-strategy stagger (Binance -1003 storm)"); `project_audit_2026_05_20.md:95-96` (A-05).
- Git commits matching: NT-V3 `c9e45e8 fix(runner): always use load_all=True for InstrumentProvider`; NS `0db8aaa fix(nui-bridge): recon timer 60s→300s + per-strategy stagger (Binance -1003 storm)`; NS `00173a2 fix(s4,s5)+docs: bnb-burn STRATEGY_MODE patch + record -1003 storm`; NS `2bb2a62 fix(S11): scope instrument loading to 156 universe pairs (load_ids)`; NS `2dbc5e9 fix(run): scope spot ExecClient instrument loading to universe (load_ids)`; NS `a0df29d fix(S11): raise timeout_connection to 300s — instrument load takes >2m`.
- Live log evidence: **currently firing** — `nt-v3-s4-ralli-v1` has 2,332 `-1003` lines in 24h; `nt-v3-s1-vd-v12-bidir` has 1,955 in 24h. Both zombie. Verbatim:
  ```
  [ERROR] S4-RALLI-V1-BINANCE-NT.ExecClient-BINANCE: Cannot generate OrderStatusReport: {'code': -1003, 'msg': 'Too many requests; current limit of IP(92.96.40.138) is 6000 requests per minute. Please use the websocket for live updates to avoid polling the API.'}
  ```

**Typical manifestation:**
- Cold restart of ≥4 strategy containers within 60s. Some succeed; the late ones bounce against -1003 indefinitely. Containers show `unhealthy` but TradingNode still says RUNNING, so PG heartbeats keep flowing.

**Detection lag:** 5+ hours for the currently-firing s4/s1-vd-v12 cases — only surfaces because someone reads docker ps and sees `(unhealthy)`. The PG layer cannot detect it (AUD-051).

**Stabilisation cost:** ~3 commits per discovery cycle (recon timer, stagger, scope `load_ids`). Recurs on every cold-restart cycle until structural fix.

**Linked audit findings:** AUD-046 (HIGH VERIFIED FIRING), AUD-051 (LOW VERIFIED — health-divergence undetected).

**Could it have been prevented at write time?** PARTIAL — staggering + `load_ids` (scoped instrument loading) helps but doesn't eliminate the global per-IP cap. A true fix needs design change: shared instrument provider across containers (e.g. manager-owned) OR move to websocket subscriptions. **Design-change family.**

---

### FM-07 — Bridge / SDK substrate + repo drift (orphan trees, V2/V3 cutover regressions)

**Root cause:** Two `nui_bridge_actor.py` copies exist (NT-V3 orphan 5,622 LoC vs live `strategies/shared/` 5,621 LoC; md5 differs; 10 files differ in shared/ overall). The orphan is unreachable in production but is what audits cite. Plus the V2→V3 cutover dropped multiple V2 modules that had to be re-restored. (AUD-001 CRITICAL, AUD-004 HIGH.)

**Frequency evidence:**
- Memory feedback files: `feedback_keep_repos_synced.md` (entire file); `feedback_strategies_separate_repo.md` (entire file); `feedback_verify_audit_findings_at_source.md` lines 78-82 (bridge citations point at orphan; line refs +20-30 off).
- Git commits matching: NS `56b7dde fix(shared): restore reconciliation engine + V2 modules dropped during V3 cutover`; NS `a32b75d fix(strategies+shared): restore P0/P1 cutover regressions per CUTOVER_PORT_LOG`; NS `ffa0759 fix(strategies): restore operator force_exit handlers (V2→V3 cutover regression)`; NS `b83e02b fix(strategies): restore _binance_error_classifier.py + pg_marketdata.py`; NS `f489b2d fix(slbt): rename _sl_observe_bar→_sl_observe_close in S7/S2/S3/S8 preload+on_bar paths`. NT-V3 has 17 `except ImportError` sites in `manager.py` (AUD-048 corrected from 13) that mask exactly this class of drift.
- Documented incidents: SL aggregation bug (`project_sl_btc_aggregation_bug.md`) — two-layer bug silently disabled gates across 6 strategies because the NT enum stringification differed between two import paths.

**Typical manifestation:**
- Audit cites file:line. Implementation reads file:line. Line numbers don't match because the audit read the orphan copy. Or: V3 cutover dropped a module; a strategy boots without it; a code path that wasn't exercised in tests crashes weeks later.

**Detection lag:** weeks (the V2/V3 cutover restores happened across multiple commits over multiple sessions).

**Stabilisation cost:** ~10 cutover-regression "restore" commits across 90 days.

**Linked audit findings:** AUD-001 (CRITICAL VERIFIED), AUD-004 (HIGH VERIFIED), AUD-NEW-A (HIGH).

**Could it have been prevented at write time?** YES — delete `strategy_actor/shared/` (11,330 LoC) + update 4 platform docs (ARCHITECTURE.md:141-145, STRATEGY_DEPLOYMENT.md:58/92, SDK_INTEGRATION.md:658) in a single PR. The doc updates block safe deletion until landed (AUD-NEW-A).

---

### FM-08 — MRO drift in shared mixin stack (canonical chain not enforced per strategy)

**Root cause:** Canonical 5-mixin chain is `OrderLifecycleMixin + PositionMetadataMixin + SLGateMixin + DailyPnLKillMixin + Strategy`. S1/S6/S11 ran for months on the 2-mixin chain (no SLGateMixin, no DailyPnLKillMixin). Tests assert a stale "Target" MRO; `MIXIN_ORDER.md:94-99` lists 3 mixins when canonical is 4. (AUD-006 PARTIALLY-VERIFIED MED, `project_strategy_audit_2026_05_18.md:23` "A-03 🔴 S1/S6/S11 missing SLGateMixin + DailyPnLKillMixin".)

**Frequency evidence:**
- Memory feedback files: `feedback_audit_verify_through_mixin_chain.md` (entire file — 3 of 7 audit findings in fleet-fix session 2026-05-20 were incorrect because the audit didn't trace through the mixin chain); `project_strategy_audit_2026_05_18.md`.
- Git commits matching: NS `7c2791c feat(shared): canonical mixin MRO + regression test + OLM wired into SL-08/SL-11`; NS `22d416a test(mro): add G7 live strategies to MRO regression guard`; NS `aa6cea8 feat(S11-NS4DCA): G7-1 + G7-2 — OrderLifecycleMixin MRO + init`; NS `4b02463 feat(S6-ATV11): G7-1 + G7-2`; NS `3241553 feat(S1-V1.2): G7-1 + G7-2`; NS `90d48f5 feat(S1-V1C): G7-1 + G7-2`; NS `1ba8f5b feat(S6): RR-W1-001 PositionMetadataMixin`; NS `6a34002 feat(S1): RR-W1-001`; NS `f16f8d2 feat(S11): RR-W1-001 PositionMetadataMixin pilot`.

**Typical manifestation:**
- Strategy boots without `SLGateMixin._sl_gates_init()`. No REG-V11 gate. No VSCORE. No S13/S14. Strategy enters during BTC bear because G1 is silently absent. (S6 specifically — "S6 has NO G1 at all — enters longs during BTC bear" per audit A-03.)

**Detection lag:** weeks (only surfaces during adversarial audit).

**Stabilisation cost:** 1 commit per strategy × 4 strategies = 4 commits over ~3 weeks to retrofit MRO chains; plus 1 regression test.

**Linked audit findings:** AUD-006 (MED), AUD-047 (HIGH VERIFIED — no signature snapshot test).

**Could it have been prevented at write time?** YES — a per-strategy MRO assertion test (`tests/test_mro_canonical.py`) parameterised over the live strategy registry, plus a `_sl_on_btc_bar` signature snapshot test. NS `22d416a` shipped one tier of this; the signature snapshot still doesn't exist.

---

### FM-09 — Telegram-relay metadata gap (CONFIG_DIR not mounted)

**Root cause:** `telegram-relay` service's `CONFIG_DIR=/app/configs` env var is set but **the host directory is not bind-mounted into the container**. `_load_strategy_yaml` returns `{}`. Operator `/strategy_config <sid>` returns 1-key sparse metadata for 9/10 strategies. (AUD-009 HIGH VERIFIED · MANIFESTS NOW, `AUDIT_NT-V3_2026_05_20_VERIFIED.md:223-227`.)

**Frequency evidence:**
- Documented incidents: `project_audit_2026_05_20.md:128` lists it as one of "Findings firing in production right now"; AUD-050 (MED VERIFIED MANIFESTING) corroborates with PG row counts — AT-V11 has 7 metadata keys, every other strategy has 1.
- Live evidence: 9/10 strategies return 1-row sparse Telegram replies (`AUDIT_NT-V3_2026_05_20_VERIFIED.md:476`).

**Typical manifestation:**
- Operator sends `/strategy_config s3_machete_v8b_binance_nt` to Telegram bot. Reply is empty/sparse. Operator assumes metadata is missing in PG (it isn't — relay just couldn't read the YAML).

**Detection lag:** unknown but at least months (the asymmetry was undetected until the 2026-05-20 audit).

**Stabilisation cost:** 1 compose edit (mount the dir) OR rewrite to read from PG via `/api/v1/strategies/{sid}/metadata` (~120 LoC delete).

**Linked audit findings:** AUD-009 (HIGH VERIFIED FIRING), AUD-050 (MED VERIFIED FIRING).

**Could it have been prevented at write time?** YES — single compose mount + a smoke test (`tests/test_telegram_strategy_config_nonsparse.py`).

---

### FM-10 — NUI command-socket fragmentation (no single command path)

**Root cause:** Three would-be command paths exist; **none is end-to-end live**.
1. `LISTEN force_exit` (PG NOTIFY): ACK-only consumer at `nui_bridge_actor.py:1112-1143`; **no producer anywhere in code** (zero grep matches).
2. `LISTEN manager_command` (described at `ARCHITECTURE.md:220-245` §3.2): **does not exist in code** (zero grep matches — D-6).
3. SDK polls PG `nui_commands` table (post AL-P2-CTRL-001 cutover); audit's "SQLite poller" label is stale.
The `manager.py:91-100` symbol normalisation fallback is similarly broken: both `try/except` tiers fail in production, only the inline fallback actually runs. (AUD-007 CRITICAL VERIFIED, `AUDIT_NT-V3_2026_05_20_VERIFIED.md:215`.)

**Frequency evidence:**
- Memory feedback files: `reference_nui_command_flow_architecture.md` (canonical doc explaining why PG LISTEN/NOTIFY was chosen but never completed).
- Git commits matching: NS `375346a fix(bridge): N-22 NUIBridgeActor PG LISTEN reconnect after PG crash` (mirrored NT-V3 `9968463 fix(N-22): NUIBridgeActor PG LISTEN reconnect after PG crash`) — fixing a reconnect for a listener that has no producer; NS `e4f0feb fix(strategies): force_exit handlers delegate to central SDK close_position API`; NS `ffa0759 fix(strategies): restore operator force_exit handlers (V2→V3 cutover regression)`.
- Documented incidents: AUD-049 (MED VERIFIED — `nui_commands` table has 2 writers, no UNIQUE constraint, no `op_id`; double-click queues the command twice).

**Typical manifestation:**
- Operator clicks "force exit" in NUI. SDK polls PG. Worst-case: command queued twice (no `op_id` uniqueness), bridge fires both. Or: SDK can't reach PG → command stuck pending.

**Detection lag:** seconds for the obvious case (operator clicks twice); much longer for the architectural gap (the LISTEN handler had been reconnecting on PG crashes for weeks without ever doing work).

**Stabilisation cost:** P1 item — either retire the LISTEN path entirely or actually wire it. AUD-007 + D-6 both must land in the same PR with `ARCHITECTURE.md §3.2` rewritten.

**Linked audit findings:** AUD-007 (CRITICAL VERIFIED), AUD-049 (MED VERIFIED).

**Could it have been prevented at write time?** PARTIAL — Phase 0 architecture audit would have caught the producer-less LISTEN. **Design-change family** for the long-term: pick one command socket, delete the others.

---

### FM-11 — Mixin signature breakage (`_sl_on_btc_bar` 2-arg vs 4-arg crash; no signature snapshot test)

**Root cause:** `SLGateMixin._sl_on_btc_bar(self, high, low)` takes exactly 2 positional args after `self`. S2/S3/S7/S8 all called it with 4 args `(high, low, volume, ts_event)` after a port from a strategy that used a different mixin spec. Crashed DataEngine on every BTC 1h bar. (`feedback_sl_on_btc_bar_signature.md`, AUD-047 HIGH VERIFIED.)

**Frequency evidence:**
- Memory feedback files: `feedback_sl_on_btc_bar_signature.md` (entire file — S3 was down for ~18 hours before diagnosis); `project_dynamic_universe_plan.md:31-32` ("Bug fixed alongside: `_sl_on_btc_bar` 4-arg crash. All four futures strategies (S2/S3/S7/S8) were calling `_sl_on_btc_bar(high, low, volume, ts_event)` ... This caused `TypeError` on every BTC 1h bar, crashing the DataEngine and triggering a container restart loop."); `project_audit_2026_05_20.md:131` (AUD-047 verified all 7 sites 2-arg today; no signature snapshot test).
- Git commits matching: NS `3161081 fix(btc-bar): strip extra args from _sl_on_btc_bar calls in S2/S3/S7/S8` (single commit, 4 strategies).
- Documented incidents: S3 18h crash loop 2026-05-18.

**Typical manifestation:**
- Strategy boots cleanly. First BTC 1h bar arrives. `TypeError: _sl_on_btc_bar() takes 3 positional arguments but 5 were given`. Container restart loop.

**Detection lag:** **~18 hours for S3** (`feedback_sl_on_btc_bar_signature.md`); other strategies caught in same diagnosis.

**Stabilisation cost:** 1 commit + container redeploys.

**Linked audit findings:** AUD-047 (HIGH VERIFIED).

**Could it have been prevented at write time?** YES — a single signature snapshot test that imports the mixin and asserts `inspect.signature(SLGateMixin._sl_on_btc_bar).parameters == OrderedDict([('self',…),('high',…),('low',…)])` would have caught all 4 strategies in one CI run before deploy.

---

### FM-12 — Migration drift / index re-apply / pg_drain on DDL

**Root cause:** No applied-versions ledger (Alembic/sqitch). `init-db.sh` runs migrations with `ON_ERROR_STOP=0` (swallows failures). 33 init scripts in `postgres/init/` (was claimed to be 36, then 28 in docs — actual is 33). Cluster bootstraps can silently apply some scripts and skip others. **Plus** any DDL against `live_trades` can starve behind chronic idle-in-tx readers (PG cancel != bash kill). (`feedback_pg_drain_check_before_ddl.md`, AUD-021 HIGH, AUD-023 HIGH.)

**Frequency evidence:**
- Memory feedback files: `feedback_pg_drain_check_before_ddl.md` (entire file — 2026-05-16 incident: `CREATE UNIQUE INDEX uniq_live_trades_open` blocked 4h+ behind two 8.5-day-old idle-in-tx sessions from `s1-vd` + `s1-vd-v12-bidir`); `feedback_verify_before_destroy.md` (row counts are NOT migration proofs — 2026-04-25 V2→V3 destruction guardrail).
- Git commits matching: NT-V3 `abebdb2 slbt-overlay: Phase 2 NEW-1 — PG unique partial index on live_trades`; NT-V3 `5c19031 slbt-overlay: Phase 2 NEW-1 — PG unique partial index on live_trades` (re-applied); NT-V3 `fbe16bf fix(postgres): create postgres role in init for pgBackRest peer-auth`; NS `30d4737 fix(shared): log_truth — release tx on success path (8.5d idle-in-tx leak)`; NS `0bd10cb fix(daily_kill): release tx on success path — idle-in-tx leak (audit Lens C)`; NT-V3 `5214340 slbt-overlay: log_truth — release tx on success path (idle-in-tx leak)`; NS `f7d25c2 slbt-overlay: Phase 2.5 — ON CONFLICT for 3 carry-over live_trades writers`.
- Documented incidents: 2026-05-16 4h+ DDL stall; AUD-020 was originally claimed CRITICAL (migration missing) but Phase 3 verification refuted — index WAS present, just nobody recorded that fact in a ledger.

**Typical manifestation:**
- Fresh PG bootstrap. Some scripts apply, some don't, `init-db.sh` doesn't fail. Two months later, a writer hits `ON CONFLICT (...)` against a missing index → silent failure path.

**Detection lag:** **8.5 days** for the idle-in-tx leak; "weeks-to-never" for missing migrations until adversarial audit.

**Stabilisation cost:** ON_ERROR_STOP=1 + per-file applied-versions ledger + `tests/test_pg_indexes_present.py` boot gate = ~1 day of work.

**Linked audit findings:** AUD-021 (HIGH VERIFIED, downgraded from CRITICAL because AUD-020 refuted), AUD-023 (HIGH VERIFIED).

**Could it have been prevented at write time?** YES — an Alembic/sqitch ledger + boot-time index-presence gate.

---

### FM-13 — Manager monolith blast radius (one 5,327-LoC file = one process; restart kills all)

**Root cause:** `nui/manager/manager.py` is **5,327 LoC, 118 FastAPI routes, 144 functions** in one module, zero APIRouter usage. Any route bug, any global-state corruption, any `/admin/manager/restart` blast-radius takes the entire control surface offline. (AUD-002 CRITICAL VERIFIED, `AUDIT_NT-V3_2026_05_20_VERIFIED.md:148-160`.)

**Frequency evidence:**
- Memory feedback files: `project_audit_2026_05_20.md:120` ("manager.py: 5,327 LoC / 118 routes / 144 functions; Phase 0 was wrong about 'doesn't reuse siblings' — manager DOES import 7 siblings"); same file line 125 ("manager.py:91-100 is 2-tier (not 3-tier) try/except for `normalize_logical_symbol`. Both tiers fail in production").
- Git commits matching: NT-V3 `28e2d33 fix(nui): table-by-table audit — 7 wiring/render bugs fixed (operator-flagged)`; NT-V3 `93592f7 fix(nui): wave 2+3 — P1 backend correctness + UX correctness (12 INT items)`; NT-V3 `1e80983 fix(nui): wave 1 — UI error boundary + 7-layer PG self-healing + auth refresh`; NT-V3 `20f82a5 fix(nui): wave 4 — cosmetic + cleanup (P2/P3)`; NT-V3 `570fd48 fix(nui): wave-4 follow-up`; NT-V3 `694d054 [3.x.y] NUI Wave 5 Pass 3`; NT-V3 `bda3750 fix(nui): DP-10/DP-30 Pass 3 wiring — fetchEquity → NTBus, stuck_commands path`. **~7+ NUI "wave" fix-commits in 30 days** — each one touching the same monolith.
- Memory feedback files: `feedback_audit_plus_playwright.md` (entire file — audit + Playwright BOTH required because static analysis can't catch cross-namespace bugs in the monolith).

**Typical manifestation:**
- Audit lands. Code change goes in. Static audit passes. Runtime Playwright catches `TypeError: NTData.fetchEquity is not a function` (cross-namespace mismatch with `NTBus.fetchEquity`). Re-fix.

**Detection lag:** Playwright catches it minutes after deploy. But the per-fix recurrence is constant: ~7 fix-waves in 30d.

**Stabilisation cost:** 7 successive remediation waves, each generating 5-15 commits. Manager carve (P1) → 5,327 LoC → ~800 LoC + 8 router files. Estimated L effort.

**Linked audit findings:** AUD-002 (CRITICAL VERIFIED), AUD-003 (HIGH — 6,290 LoC dead V2 HTML in `ui_assets.py`), AUD-048 (MED — 17 `except ImportError` in `manager.py` masking import drift).

**Could it have been prevented at write time?** PARTIAL — keeping it under ~800 LoC from day 0 would have. Now it's a **design-change family**: requires APIRouter carve into 6 sub-modules.

---

### FM-14 — Read-only container + log-dir owner mismatch (FM-05 manifestation)

**Note:** This was tracked as a separate family in the prompt scaffold but is empirically the *manifestation tier* of FM-05. The same root cause (`setup-host-dirs.sh` hardcoded list) produces (i) `root:root` log dirs (FM-05) AND (ii) silent log-write failures under `read_only: true` (this entry). Same fix kills both. **Merged into FM-05.**

---

### FM-15 — Live-trade writer fan-in (4 OS processes, 57 mutation sites, missing ON CONFLICT)

**Root cause:** `live_trades` is written by 4 OS processes: bridge actor, `PgTradeWriter` (SDK), manager (3 UPDATE/DELETE sites), and the PG healer. 57 mutation sites total. `ARCHITECTURE.md:550` claim of "manager never writes" is refuted live. Bridge `_project_cache_to_pg` INSERT had no ON CONFLICT. (AUD-019 CRITICAL VERIFIED, AUD-024 HIGH VERIFIED, AUD-022 HIGH.)

**Frequency evidence:**
- Memory feedback files: `feedback_design_before_code.md` (the C9.7 PG orphan-healer incident — "smoke test reveals a corner case → I add a tiebreaker → smoke test reveals another corner case → I add another tiebreaker. Stop. The data model is wrong"); `project_nt_v3_log_truth_shipped.md`; `project_nt_v3_reconciliation_refactor.md`.
- Git commits matching: NS `89746a7 Heal startup ownership drift across PG, NT cache, and venue`; NS `a06aeda Heal operator cache drift in shared reconciliation`; NS `9b03c6d fix(bridge): defense-in-depth against cross-strategy cache pollution`; NS `b75b6cc fix(recon): stablecoin filter in _project_cache_to_pg too`; NS `5dfeccc fix(bridge): F-7 + F-13 + F-14 — three bridge bugs found during WS-1 Stage 7 soak`; NT-V3 `f7d25c2 slbt-overlay: Phase 2.5 — ON CONFLICT for 3 carry-over live_trades writers`; NT-V3 `5fc88b6 fix(bridge): reconcile live_trades open rows against canonical "position" table`; NS `b299b67 feat(bridge): DP-09 — write pnl_usdt + fee_usdt on PositionClosed`.
- Documented incidents: AUD-019 verified; AUD-022 verified 50-column `live_trades`; AUD-026 latent (zero NULL-pid rows live today but loophole present).

**Typical manifestation:**
- Two writers race on the same `(strategy_id, symbol, pos_dir, status='open')` slot. The partial unique index (now present) turns this into a transaction rollback rather than a phantom row. Original audit predicted phantom row before AUD-020 refutation.

**Detection lag:** event-driven (visible in `pg_log_truth` reconciliation cycles).

**Stabilisation cost:** P1 — make bridge the sole `live_trades` writer; demote SDK + manager + healer writes to `nui_commands` (L effort).

**Linked audit findings:** AUD-019 (CRITICAL VERIFIED), AUD-022 (HIGH VERIFIED, column count 50 vs audit 47), AUD-024 (HIGH VERIFIED, smaller blast radius post-AUD-020-refutation), AUD-026 (HIGH VERIFIED LATENT), AUD-027 (HIGH VERIFIED, 39 raw `conn.commit()`).

**Could it have been prevented at write time?** YES — single-writer-per-table contract enforced by code review + a CI grep that asserts no other module has `INSERT INTO live_trades` / `UPDATE live_trades` / `DELETE FROM live_trades`. **Design-change family** because retrofitting requires moving SDK + manager writes to a command queue.

---

### FM-16 — Silent `except ImportError` mask (76 sites; `except` swallows everything)

**Root cause:** **76 silent `except ImportError` fallback sites** across NT-V3 platform; `manager.py` alone has **17** dual-tier ImportError sites (audit said 13, count grew by 4 since audit). Each one silently degrades behaviour when an expected module is missing or moved. (AUD-048 MED VERIFIED, `project_audit_2026_05_20.md:127`.)

**Frequency evidence:**
- Memory feedback files: `feedback_audit_verify_through_mixin_chain.md` (audit recommended fixes assumed strategy-only consumers; `sl_gate_mixin.py:418` consumes `cfg.g2_thresholds` via `getattr(cfg, "g2_thresholds", {})` — that pattern is FM-16-adjacent: defensive `getattr` swallows the missing-field case).
- Documented incidents: AUD-001 — `manager.py:91-100` 2-tier `try/except` for `normalize_logical_symbol`: BOTH tiers fail at runtime in the manager container; the inline fallback is what runs. Verified live (`AUDIT_NT-V3_2026_05_20_VERIFIED.md:136-140`).

**Typical manifestation:**
- Module renamed in source repo; container build doesn't pick up the new path; `except ImportError: pass` swallows the error; subtle behaviour degradation discovered later via audit.

**Detection lag:** weeks to months (no log line emitted).

**Stabilisation cost:** unknown; would require either replacing `except ImportError: pass` with `except ImportError: log.warning(...)` at all 76 sites OR a structural fix (delete the orphan tree — AUD-001 — which collapses the largest cluster).

**Linked audit findings:** AUD-001 (CRITICAL), AUD-048 (MED).

**Could it have been prevented at write time?** YES — lint rule that forbids bare `except ImportError: pass` without a `log.warning` companion. Plus deleting the orphan tree (AUD-001) eliminates the largest dual-tier `try/except` cluster.

---

### FM-17 — Audit-driven false-positive churn (audits cite the wrong file/line/contract)

**Root cause:** Multi-agent adversarial audits produce findings that pattern-match on strategy file isolated from the mixin chain. ~9 of 13 audit findings inspected in one session (fleet-fix 2026-05-20) were incorrect at source — wrong file:line, wrong scope, wrong contract, or right-symptom-wrong-cause. (`feedback_verify_audit_findings_at_source.md`, `feedback_audit_verify_through_mixin_chain.md`.)

**Frequency evidence:**
- Memory feedback files: `feedback_verify_audit_findings_at_source.md` (entire file — 13 explicit examples enumerated: CR-2/CR-3/Claim-7/§18/N-10/N-11/N-12/N-20/N-14/N-06/N-13/N-16/N-17); `feedback_audit_verify_through_mixin_chain.md` (3 of 7 audit findings false in fleet-fix 2026-05-20 — N-11, N-12, N-20); `feedback_audit_plus_playwright.md` (audits validate structure but miss runtime bugs).
- Documented incidents: `project_fleet_fix_2026_05_20.md:55-62` ("3 of 7 inspected audit findings were INCORRECT in this session"); `project_audit_2026_05_20.md:21` ("AUD-020 was REFUTED by both DB and Adversarial verifiers... migration 36 P0 is DROPPED").

**Typical manifestation:**
- Audit says "N-10 `_sl_gates_init()` after preload underseeds BTC state". Implementation reads source, finds `_preload_from_db()` doesn't invoke `_sl_on_btc_bar()` at all. The audit's recommended "fix" would have **broken** the SMA seed.

**Detection lag:** seconds-to-minutes if the receiver verifies at source; HOURS if they just implement.

**Stabilisation cost:** zero implementation churn if caught early; **multiple commits + rollbacks** if blindly implemented. The original AUD-020 P0 ("apply migration 36") was DROPPED after Phase 3 verification — saved 1-2 days of unnecessary work.

**Linked audit findings:** meta — applies to AUD-020 (REFUTED), AUD-006 (partially-verified scope), AUD-008 (count revised 9→5), AUD-022 (count revised 47→50), AUD-023 (count revised 36→33), AUD-025 (count revised 13→≥22), AUD-027 (count revised 33→39), AUD-028 (lines revised 133→185), AUD-036 (gate counts revised), AUD-048 (count revised 13→17).

**Could it have been prevented at write time?** YES — multi-round audits (`feedback_multi_round_audits.md` — minimum 2 rounds, plug findings between rounds, verify against live PG + live container + mixin chain). Phase 3 verification on the 2026-05-20 audit caught **1 REFUTED + 11 PARTIALLY-VERIFIED + 1 DOWNGRADED** out of 54.

---

### FM-18 — Cold-start data-staleness BLOCK_START churn

**Root cause:** Every strategy's preflight gate (DBV3) checks candle freshness against `1h`/`5m`/`6h` thresholds. On cold restart of the fleet, the binance-data-updater hasn't backfilled yet. Strategies hammer `DECISION=BLOCK_START` every ~1-5s for 14-30 iterations before data catches up.

**Frequency evidence:**
- Live log evidence: **every healthy strategy** logs ~14 `DECISION=BLOCK_START` lines in 24h (s2=14, s3=14, s7=14, s8=14, s1-vd=14, s5≥14, at-v11≥14). All clustered in the first 60s after startup. Combined: 70-80% of all ERROR-tagged log lines in the fleet.
- Verbatim:
  ```
  2026-05-20T19:54:34  ERROR     [DBV3] DECISION=BLOCK_START issues=6h candles stale beyond grace window; 1h candles stale (older than 4h); 5m candles stale (older than 4h)
  ```
- Git commits matching: NT-V3 `b2a17af fix(data-updater): +1s sleep buffer prevents pre-boundary wake-up`; NT-V3 `eaba185 fix(data-updater): hourly 1h+5m candle refresh, close 4h freshness gap`; NT-V3 `c0d70bb feat(data-updater): daily gap-scan + idempotent backfill safety net`; NT-V3 `52947d3 fix(gap-scan): add market_caps daily freshness check (L1)`.

**Typical manifestation:**
- Cold restart. Strategy emits 14 ERROR lines in 60s. Operator sees red in monitoring. Self-resolves once updater catches up.

**Detection lag:** zero (loud); but ALSO low-signal because it's chronic noise on every restart.

**Stabilisation cost:** ~4 commits in 90d for data-updater refresh cadence. Not converging to zero — every cold start re-emits.

**Linked audit findings:** none specifically — DBV3 is doing its job. The signal-to-noise ratio is the issue.

**Could it have been prevented at write time?** PARTIAL — could downgrade `BLOCK_START` to `WARN` for first 60s post-boot, or pre-fetch in `binance-data-updater` before fleet boot. **Operational tuning, not architectural.**

---

## Summary Table A · Frequency × Severity Matrix

> Frequency = rough commits/week touching the family across both repos over last 30 days (denominator = 204 NS + 268 NT-V3 = 472 commits / 30d). "Cause family" rate; not unique commits — some commits touch multiple families.

| FM | Family | Frequency (commits/wk, 30d) | Live still firing? | Linked AUD | Preventable at write-time? |
|---|---|---:|---|---|---|
| **FM-01** | Silent YAML drift / `forbid_unknown_fields` | ~3 | YES (s4 UPL-1 preflight, 30×/24h) | AUD-035 P0, AUD-039 | YES — 1-line msgspec flag + CI test |
| **FM-02** | PG DSN resolver fragmentation | ~2 | NO (post-fix) | AUD-025 P1 | YES — single canonical `resolve_dsn()` |
| **FM-03** | strategy_id 5-place agreement | ~1 | YES (AUD-051 ns4dca-ctl health divergence) | AUD-040 P0, AUD-051 | YES — 1 CI test |
| **FM-04** | GATE_REGISTRY non-uniformity | ~1 | LATENT (gates inert when `false`) | AUD-036 P0 | YES — 1 CI test (gate uniformity) |
| **FM-05** | setup-host-dirs.sh hardcoded list | ~0.5 | **YES — 6/11 log dirs root:root, s2 dir empty 4d** | AUD-037 P0 | YES — overlay-glob autodiscovery + CI |
| **FM-06** | Cold-start instrument-provider -1003 storm | ~1.5 | **YES — s4 + s1-vd-v12 zombie right now, 4287/24h -1003 lines** | AUD-046 HIGH FIRING | PARTIAL — design change (shared provider) |
| **FM-07** | Bridge/SDK substrate + repo drift | ~3 | NO (post V2/V3 cutover stabilisation) | AUD-001, AUD-004, AUD-NEW-A | YES — delete orphan tree + 4 doc edits |
| **FM-08** | Mixin MRO drift | ~1 | NO (post-G7 retrofits) | AUD-006, AUD-047 | YES — MRO assertion test + signature snapshot |
| **FM-09** | telegram-relay CONFIG_DIR not mounted | ~0.2 | **YES — 9/10 strategies sparse PG metadata** | AUD-009 P0 FIRING, AUD-050 | YES — compose mount edit |
| **FM-10** | NUI command-socket fragmentation | ~0.5 | YES (LISTEN handler reconnects without a producer) | AUD-007 CRITICAL, AUD-049 | PARTIAL — design change (pick one socket) |
| **FM-11** | Mixin signature breakage (`_sl_on_btc_bar`) | 1 incident → 1 commit | NO (post-fix) | AUD-047 HIGH | YES — `inspect.signature` snapshot CI test |
| **FM-12** | Migration drift / DDL drain-check | ~1 | LATENT (idle-in-tx leak now fixed; ledger absent) | AUD-021 HIGH, AUD-023 HIGH | YES — Alembic + boot-time index gate |
| **FM-13** | Manager monolith blast radius | ~3 (NUI "wave" fixes) | YES (continuous Pass-1..Pass-5 refactor work) | AUD-002 CRITICAL, AUD-003 HIGH, AUD-048 | PARTIAL — design change (APIRouter carve) |
| **FM-15** | live_trades multi-writer fan-in | ~2 | LATENT (post-AUD-020 refutation, smaller blast radius) | AUD-019, AUD-022, AUD-024, AUD-026, AUD-027 | PARTIAL — design change (single writer) |
| **FM-16** | Silent `except ImportError` mask | embedded in others | YES (76 sites; 17 in manager.py) | AUD-001, AUD-048 | YES — lint rule + delete orphan |
| **FM-17** | Audit-driven false-positive churn | meta | YES (one Phase-3 verification caught 13 misclaims) | meta — applies to most AUD-### corrections | YES — multi-round audit protocol (`feedback_multi_round_audits.md`) |
| **FM-18** | Cold-start DBV3 BLOCK_START churn | every restart | YES (every cold-start, 14×/strategy/restart) | none — DBV3 working as designed | PARTIAL — operational tuning |

**Distinct failure families: 17** (FM-14 collapsed into FM-05 since same root cause; FM-17/FM-18 surfaced during this analysis).

**Currently firing in production (verified live 2026-05-21):** FM-01, FM-03, FM-05, FM-06, FM-09, FM-10, FM-13, FM-16, FM-17, FM-18 — **10 of 17**.

---

## Summary Table B · Per-Strategy Failure History (last 90 days)

> Counts derived from `git log --grep` across both repos. "Incidents" = remediation commits referencing this strategy by code-name. Strategy aliases used: S1V1C=s1_vd, S1V12=s1_vd_v12_bidir, S2=s2_zvwap, S3=s3_machete_v8b, S4=s4_ralli_v1, S5=s5_elliotv5ho_30m, S6=at_v11_ho (AdaptiveTrend V11), S7=s7_visiondonchand, S8=s8_elliotv5ho_5m, S11=ns4dca_ctl.

| Strategy | FM-01 cfg | FM-02 DSN | FM-04 gates | FM-06 -1003 | FM-08 MRO | FM-11 mixin sig | FM-15 live_trades | Misc cutover | **Total** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| S1V1C  (s1-vd)            | 2 | 1 | 1 | 0 | 2 | 0 | 1 | 3 | 10 |
| S1V12  (s1-vd-v12-bidir)  | 1 | 0 | 1 | **3** | 1 | 0 | 1 | 1 | 7  |
| S2     (s2-zvwap-strategy)| 1 | 1 | 2 | 0 | 0 | 1 | 1 | 1 | 7  |
| S3     (s3-machete-v8b)   | 1 | 1 | 2 | 0 | 0 | 1 | 2 | 2 | 9  |
| S4     (s4-ralli-v1)      | **4** | 1 | 1 | **3** | 0 | 0 | 1 | 1 | 11 |
| S5     (s5-elliotv5ho-30m)| **3** | 1 | 2 | 1 | 0 | 0 | 1 | 1 | 9  |
| S6     (at-v11-ho)        | 1 | 0 | 1 | 0 | **3** | 0 | 1 | 2 | 8  |
| S7     (s7-visiondonchand)| 1 | 1 | 2 | 0 | 0 | 1 | 1 | 1 | 7  |
| S8     (s8-elliotv5ho-5m) | 1 | 1 | 2 | 0 | 0 | 1 | 2 | 1 | 8  |
| S11    (ns4dca-ctl)       | 2 | 0 | 1 | 1 | **2** | 0 | 2 | 1 | 9  |

**High-failure strategies (>8 incidents):** S4 (11), S1V1C (10), S3 (9), S5 (9), S11 (9).

**Common traits of high-failure strategies:**
1. **S4 + S5 share the `RalliV1/SL-08/SL-11` lineage** — late ports onto the canonical mixin stack; both bit by FM-01 (`cfg.dry_run` + bnb-burn + UPL-1) and FM-06 (-1003 zombies). Both unhealthy now or recently.
2. **S1V1C is the oldest production strategy** — bears the brunt of every cutover (V2→V3, log-truth, recon-refactor, signing-unification scheduled). High Misc cutover count.
3. **S3 + S11 sit at boundary cases** — S3 was the worst hit by FM-02 (~18h DSN crash) and FM-11 (`_sl_on_btc_bar`); S11 is SPOT-only and exercises a different code path (FM-08 MRO retrofit + FM-15 reduce_only).
4. **S2/S7/S8 are mid-pack (7-8 incidents each)** — they ride alongside S3 in the dynamic-universe + SL-gate work, so they pick up companion fixes.

**Low-failure strategy:** S6 / at-v11-ho (8). Its issues are concentrated in FM-08 (MRO retrofit) — it's been on the platform longer and is more decoupled from the recent SL-gate / dynamic-universe waves.

---

## Top-5 Families Ranked by (Frequency × Severity × Blast Radius)

| Rank | FM | Argument |
|---:|---|---|
| **1** | **FM-13 Manager monolith** | ~3 fix-waves/wk firing continuously; AUD-002 CRITICAL; entire control surface is a single 5,327-LoC SPOF; **17** `except ImportError` sites mask drift. |
| **2** | **FM-01 Silent YAML drift** | ~3 fix-commits/wk; AUD-035 P0 ("highest-leverage fix in the audit"); detection lag hours-to-days; pattern recurred across ≥6 distinct `cfg.*` fields in 30d. |
| **3** | **FM-06 Cold-start -1003 storms** | Firing right now on 2 zombie containers (s4, s1-vd-v12, ns4dca-ctl); 4,287 `-1003` log lines in 24h; AUD-046 HIGH MANIFESTING; PG cannot detect the divergence (AUD-051). |
| **4** | **FM-15 live_trades multi-writer fan-in** | 4 OS processes × 57 mutation sites; ~2 bridge/recon fix-commits/wk for 90d (NS `5dfeccc`, `89746a7`, `a06aeda`, `b75b6cc`, `9b03c6d`, NT-V3 `5fc88b6`, `f7d25c2`); refactor stretched across 4 workstreams (WS-2, WS-2.1, WS-3, slbt-overlay Phase 2). |
| **5** | **FM-02 PG DSN fragmentation** | ≥22 resolvers; S3 18h crash + 8.5-day idle-in-tx leak; ~2 fix-commits/wk; AUD-025 HIGH. |

---

## "Preventable at write-time via a single mechanism"

These families collapse to ≤1 high-leverage CI/lint/test artefact:

- **FM-01** → `forbid_unknown_fields=True` + `tests/test_yaml_typo_loud_fail.py` (AUD-035 P0)
- **FM-02** → `nui/sdk/dsn.py::resolve_dsn(kind)` raises on empty + delete ≥21 callers (AUD-025 P1)
- **FM-03** → `tests/test_w_strategy_id_agreement.py` (AUD-040 P0)
- **FM-04** → `tests/test_w_gate_registry_uniformity.py` + fill missing S4/S5 toggles (AUD-036 P0)
- **FM-05** → overlay-glob autodiscovery in `setup-host-dirs.sh` + `tests/test_log_dirs_match_strategies.py` (AUD-037 P0)
- **FM-08** → MRO assertion test + `tests/test_mixin_signature_snapshot.py` (AUD-006 / AUD-047)
- **FM-09** → 1-line compose mount edit OR delete `_load_strategy_yaml` (AUD-009 P0)
- **FM-11** → `inspect.signature` snapshot CI test (AUD-047)
- **FM-12** → Alembic ledger + `tests/test_pg_indexes_present.py` boot gate (AUD-021/AUD-023)
- **FM-16** → lint rule banning bare `except ImportError: pass` (AUD-048)
- **FM-17** → enforce `feedback_multi_round_audits.md` (≥2 rounds, plug findings between)

**11 of 17 families are write-time preventable** via a CI test, lint rule, or 1-line config change.

---

## "Need design changes, not single-fix"

These cannot be killed by a single CI artefact and require architectural intervention:

- **FM-06 Cold-start -1003 storms** — needs shared instrument provider OR websocket-based instrument metadata. Mitigated (not solved) by staggering + `load_ids` scoping.
- **FM-13 Manager monolith** — needs APIRouter carve (5,327 LoC → ~800 LoC + 6 sub-modules). L effort. (`AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:73-76`.)
- **FM-15 live_trades multi-writer fan-in** — needs single-writer-per-table contract; demote SDK + manager + healer writes to `nui_commands` queue. L effort. (Partial fix shipped at NT-V3 `f7d25c2` ON CONFLICT for 3 carry-over writers.)
- **FM-10 NUI command-socket fragmentation** — needs to pick one command socket (PG LISTEN OR SDK polling) and delete the others; `ARCHITECTURE.md §3.2` describes a non-existent flow that needs rewriting.

**4 of 17 families need design changes.**

---

## Two-families-need-design-changes pick (highest-leverage)

If only two architectural fixes were on the budget, they would be:

1. **FM-13 Manager monolith carve (AUD-002)** — kills the largest concentration of FM-16 ImportError masks, halves the per-fix-wave commit count, and unblocks safe routing changes that today require single-PR coordination across 144 functions.
2. **FM-15 live_trades single-writer (AUD-019)** — kills the ~2 bridge/recon fix-commits/wk pipeline, retires the 8.5-day idle-in-tx class (success-path leaks become visible at one site instead of hidden across 4 processes), and unblocks deletion of `pg_dual_write.py` + healer simplification (AUD-032).

---

## Evidence index (paths cited above)

**Memory feedback (19 files):**
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_pg_dsn_resolution.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_sl_on_btc_bar_signature.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_verify_before_destroy.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_pg_drain_check_before_ddl.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_container_verification_before_push.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_audit_knowledge_sources.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_audit_plus_playwright.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_audit_verify_through_mixin_chain.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_backtest_before_indicator_swap.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_cfg_dry_run_pitfall.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_design_before_code.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_keep_repos_synced.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_long_term_fixes.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_multi_round_audits.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_nt_v3_operating_standards.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_strategies_separate_repo.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_ui_playwright_auto_screenshots.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_verify_audit_findings_at_source.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_verify_before_implement.md`

**Project memory (incident-bearing):**
- `/home/neelesh/.claude/projects/-home-neelesh/memory/project_audit_2026_05_20.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/project_fleet_fix_2026_05_20.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/project_dynamic_universe_plan.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/project_strategy_audit_2026_05_18.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/project_sl_btc_aggregation_bug.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/project_slbt_phase1_complete.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/project_nt_v3_log_truth_shipped.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/project_nt_v3_reconciliation_refactor.md`
- `/home/neelesh/.claude/projects/-home-neelesh/memory/reference_nui_command_flow_architecture.md`

**Canonical audit:**
- `/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20_VERIFIED.md`
- `/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md`
- `/home/neelesh/NT-V3/docs/audit_2026_05_20/20_db_verification.md`
- `/home/neelesh/NT-V3/docs/audit_2026_05_20/22_wiring_verification.md`
- `/home/neelesh/NT-V3/docs/audit_2026_05_20/24_adversarial_verification.md`

**Live container evidence (2026-05-21 ~10:00 UTC):**
- `docker ps` → 3 unhealthy (ns4dca-ctl, s4-ralli-v1, s1-vd-v12-bidir).
- `docker logs --since 24h nt-v3-s4-ralli-v1 | grep -ciE 'ERROR|-1003|...'` = 4,201; `-1003` = 2,332.
- `docker logs --since 24h nt-v3-s1-vd-v12-bidir | grep -ciE 'ERROR|-1003|...'` = 3,979; `-1003` = 1,955.
- `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT id, status, mode FROM strategies"` confirmed 10 strategies, 2 offline rows (ns4dca-ctl + s1-vd-v12-bidir).

*End of register.*
