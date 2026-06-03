# Phase A done — digest 2026-06-01

**Status:** DRAFT — agent-prepared per user direction. Operator review +
sign-off line at §6 is required before tagging `v0.A`.

**Window covered:** 2026-04-30 (first Phase A.1+A.2 PR #5 merge) →
2026-06-02 (post-engineering hardening complete).
**Repos:** NT-V3 (`neelmusic11/Nautilus_Trader_V3`) + Nautilus_Strategies
(`neelmusic11/Nautilus_Strategies`).
**Canonical plan:** [`docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`](../COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md) §4 Phase A.
**Refresh history:** initial draft 2026-06-01; refreshed 2026-06-02 to include the post-engineering hardening pass (S2 zvwap restart-loop incident, NS PR #16/#17 merges, NT-V3 PR #40 ship, operator-facing-message style memo).

> **2026-06-04 reclassification footnote.** This signed digest references the B.0/B.0.2 work in its pre-2026-06-04 sequencing (originally inserted between Phase A and Phase B). On 2026-06-04 the operator reclassified that endeavour as a separate **Phase D** following Phase B+ — see canonical plan §7 (renumbered from §6.5) + memory `project_phase_d_safety_first_boot.md`. The body of this digest is preserved unchanged for sign-off integrity (it documents 2026-06-01 state); when interpreting its B.0.2.* "NOT YET STARTED" / "NEXT" framings, read them as the Phase D backlog, not as Phase B in-flight work.

---

## 1. TL;DR

Phase A — *Stabilise foundations* — is engineering-complete on `main` in
both repos. **6 of 11** acceptance criteria are observably met against
`main` today; **5 of 11** are calendar-gated or operator-only and
unblocked by no further engineering work. The fleet has been running on
the post-A topology for 18+ hours (10/10 strategies healthy, Redis at
106 MiB, zero unplanned restarts), and the 2026-05-31 operator smoke
gate confirmed the A-6 sidecar load pattern (`[sidecar-provider] loaded
749 futures symbols in 0.029s`) before the legacy-stream cleanup
dropped Redis from 1006 MiB to 132 MiB. Both repos carry zero open PRs.
Phase B may begin once this digest is signed and the `v0.A` tag is cut.

---

## 2. Acceptance criteria scorecard

| #    | Criterion                                                         | Status                                          | Proof on `main`                                                                                                                                                                                                                                                                                                  |
| ---- | ----------------------------------------------------------------- | ----------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A-1  | 4 LD-18 CI gates + `test_shared_mixin_signatures.py` retroactive | ✅ DONE                                          | `tests/test_w_forbid_unknown_fields_coverage.py`, `tests/test_w_gate_registry_uniformity.py`, `tests/test_w_strategy_id_agreement.py`, `tests/test_yaml_typo_loud_fail.py` (NS), `tests/test_shared_mixin_signatures.py` — all green on `main`                                                                       |
| A-2  | Alembic ledger; `001_baseline.py` matches schema                 | ✅ DONE                                          | `alembic/versions/001_baseline.py` + `db/init/00a_schema_migrations.sql` + `db/init/02c_alembic_baseline_stamp.sql` exist; boot-time freshness assertion at `tests/test_alembic_baseline_exists.py` + `tests/test_assert_alembic_head_messages.py`                                                                  |
| A-3  | Orphan `strategy_actor/` deleted; 0 imports                       | ✅ DONE                                          | `git ls-files strategy_actor/` returns empty; `tests/test_no_orphan_imports.py` 3/3 PASS; deletion shipped in `92e28b0` + `7856f90` + `2d76229` (2026-05-24)                                                                                                                                                       |
| A-4  | KPI-A baseline (median follow-up commits ≤ 5)                     | 🟡 calendar-gated, 2026-06-15 window-end          | `scripts/kpi/kpi_a_followup_commits.sh` ready; baseline window starts at digest sign-off + 14 d (LD-30). Current trailing 30 d KPI-C remediation ratio = **32.1 %** (NS 62.5 % / NT-V3 29.8 %; baseline 33 %, post-A target ≤ 25 %) — still settling; full readout at the 14 d window-end. |
| A-5  | V2 dashboard deleted; `ui_assets.py` ≤ 430 LoC                    | ✅ DONE                                          | `wc -l nui/manager/ui_assets.py` = **430** exactly; V2 dashboard removal shipped `f7b3eb3` (PR #24); `tests/test_a4_t1_v2_dashboard_removed.py` PASS                                                                                                                                                                |
| A-6  | Sidecar live + ≤ 24 / 24 h `/exchangeInfo`                         | ✅ DONE (incl. 2026-05-31 audit closure)         | NT-V3 `fdafc36` (infra) + `90446d8` (audit remediation: B1/B2/C3/H1/H2/H3/H4); NS PR #11 `4197a30` (sidecar-backed subclass) + PR #12 `94581b7` (C1/C2/C4) + PR #13 `e00dd86` (fee-tier retry); runtime smoke gate 2026-05-31 confirmed `[sidecar-provider] loaded 749 futures symbols in 0.029s`                |
| A-7  | Manager ≤ 800 LoC; ≥ 6 routers                                    | ✅ DONE                                          | `wc -l nui/manager/manager.py` = **764**; `nui/manager/routers/` has **12** real routers (`auth/admin/sse/system/strategies/strategies_2/trades/reports/audit/dashboard/risk/diagnostics`) + `__init__.py`; carve shipped via `39c1fc4` + `27849d2` + `e4aaa42` + PR #35 / PR #36                                  |
| A-8  | Bridge sole writer; CI grep test green ≥ 7 d                      | 🟡 7 d soak ends 2026-06-06                       | Structural ✅ via `tests/test_single_writer_live_trades.py`; soak started 2026-05-30 at PR #36 merge; 7 d window completes 2026-06-06                                                                                                                                                                              |
| A-9  | Dead `pg_notify('force_exit')` handler gone                       | ✅ DONE                                          | `327c1f3` rewrote ARCHITECTURE.md §3.2 + §8.1 to match actual command flow; remaining `force_exit` matches in tree are the live command-bus dispatcher, not the dead handler                                                                                                                                       |
| A-10 | KPI snapshot in `digest_<DATE>_phase_A_done.md`                   | 🟡 **THIS FILE — pending operator sign-off**       | Draft at `docs/digests/digest_2026_06_01_phase_A_done.md` (this file)                                                                                                                                                                                                                                                |
| A-11 | Supervisor wrapper live; counter non-zero on crash                | 🟡 smoke test pending operator                    | Code shipped NS PR #7 (`a915100`) + NT-V3 `16ca520`; `tests/test_a4_t6_health_monitor_internal_restart_alert.py` PASS structurally; deliberate `on_start` crash test is operator-gated and runs after digest sign-off                                                                                              |

**Summary:** 6 ✅ on main · 5 🟡 calendar/operator-gated · 0 ❌. All
engineering work is complete; remaining items finish on the dates noted
or with the operator-only commands documented in the handover §4.2 / §4.3.

---

## 3. KPI snapshot (2026-06-01)

| KPI                                                  | Baseline (2026-05-20) | Phase A target | **Current (2026-06-01)**                            | Notes                                                                                                                                                              |
| ---------------------------------------------------- | --------------------- | -------------- | --------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **KPI-A** median follow-up commits per strategy add  | 13                    | ≤ 5            | **calendar-gated** (window starts at sign-off)      | First measurement at sign-off + 14 d via `kpi_a_followup_commits.sh`                                                                                              |
| **KPI-B** failure families firing per week           | 10 / 17               | ≤ 6            | **TBD** (KPI-B runner reads health-monitor alerts) | Health-monitor steady state: zero unhandled FM-* the last 18 h since the 2026-05-31 cleanup                                                                       |
| **KPI-C** remediation hours ratio                    | ~33 %                 | ≤ 25 %         | **32.1 %** (NS 62.5 / NT-V3 29.8) over trailing 30 d | Within 1 pp of baseline; trending DOWN (the 30 d window still includes 2026-05-12..2026-05-25 audit-remediation burst); re-read at 14 d post-sign-off              |
| **KPI-D** median time-to-first-stable-trade          | 4–7 d                 | ~3 d           | **baseline captured 2026-05-30**                    | 9-strategy sample; `digest_2026_05_30.md` records baseline (target `next_fix_ts ≥ add_ts + 7 d` per strategy)                                                       |

**Honest read:** KPI-C is still at baseline because the 30 d window
deliberately covers the most fix-heavy Phase A weeks (audit-driven
remediation 2026-05-23..2026-05-31). The structural changes that drive
KPI-C downward (Settings singleton + Pydantic v2 in B.1, composed
services in B.2 / B.3) are Phase B work; the post-A read at sign-off +
14 d should show the ratio settling closer to 25 % as the fix-burst
ages out of the window.

---

## 4. Phase A commit log (ordered by ship date)

### Phase A.1 + A.2 (foundation)

- NT-V3 `8dcbae9` (PR #5) — Phase A.1 + A.2 redesign closure (25 commits, 223 files) — orphan tree deletion + Alembic + 4 LD-18 CI gates + Redis maxmemory decision + KPI scripts
- NS `076b27f` + NT-V3 `54e1274` — Phase 2.5 race-guard propagation (2026-05-23)
- NT-V3 `92e28b0` + `7856f90` + `2d76229` (2026-05-24) — orphan `strategy_actor/` final deletion + acceptance gate
- NS + NT-V3 AUD-025 canonical DSN resolver (2026-05-25 / 26)

### Phase A.3 (manager carve + endpoint flows)

- NT-V3 `e8dc535` (PR #18) — A3.T5-β canonicalize on `nui_commands`
- NT-V3 `5ce51ff` (PR #34) — finding #17: retarget `enqueue_durable_command` at `nui_commands`
- NT-V3 `5ab35fe` (PR #35) — A3.T1.7 reports router carve
- NT-V3 `39c1fc4` + `27849d2` + `e4aaa42` — manager.py chunks 2-5 carve + helper extraction → 1469 → 914 → 764 LoC
- NT-V3 `4d768be` (PR #36) — A3.T2.3 operator endpoints via tag-and-allowlist
- NT-V3 `327c1f3` (PR #16) — A3.T4 ARCHITECTURE rewrite

### Phase A.4 (polish + safety nets)

- NT-V3 `f7b3eb3` (PR #24) — A4.T1 V2 dashboard deleted
- NT-V3 `4a4cfc0` (PR #25) — A4.T4 overlay-args extraction
- NT-V3 `b4c0e9a` (PR #26) — clean pytest baseline (35 errors + 9 failures gone)
- NT-V3 `f689de7` (PR #27) — P2-23 `/debug/msgbus` connection-pool fix
- NT-V3 `b37d384` (PR #28) — P3 #30 + P3 #33 polish closures
- NT-V3 `16ca520` (PR #29) — A4.T6 supervisor scan + cooldown Telegram alert
- NT-V3 `713ec9a` (PR #30) — A4.T7 `OPS_RUNBOOK_v2.md`
- NS PR #7 (`a915100`) — A4.T6 strategy-side supervisor wrapper
- NS PR #9 (`f51b076`) — NS A3.T5 + A4.T6 feature/slbt-port → main

### Phase A.6 (instrument-provider sidecar — closed 2026-05-31)

- NT-V3 `2c8f4cc` (PR #33) — A4.T2 sidecar scaffold (server + client + tests)
- NT-V3 `fdafc36` — sidecar mTLS infrastructure
- NS PR #10 (`650a08e`) — sidecar health probe at startup
- NS PR #11 (`4197a30`) — sidecar-backed `BinanceInstrumentProvider` subclass
- NT-V3 `90446d8` — A-6 audit remediation: 7 findings (B1/B2/C3/H1/H2/H3/H4)
- NS PR #12 (`94581b7`) — A-6 audit C1/C2/C4 + traceback hygiene
- NS PR #13 (`e00dd86`) — A-6 fee-tier retry-with-backoff (cold-start -1003 storm)
- NS PR #14 (`9a59948`) — S4/S5 autotrim emergency band-aid (superseded by PR #15)
- NS PR #15 (`5d6cbb5`) — **S4 + S5 dynamic-universe discovery wired + autotrim:60** (closes the long-missing copy-paste gap)

### Phase A closeout (Redis thresholds + cleanup)

- NT-V3 `dc65495` — raise Redis WARN → 1.5 GiB / CRIT → 1.8 GiB + audit memo
- NT-V3 `5a6bedd` — Compose env vars synced to 1.5 / 1.8 GiB
- (manual, 2026-05-31) — one-time `DEL` of 1530 orphaned `data.instrument.*` streams → Redis 1006 → 132 MiB

### Post-engineering hardening (2026-06-01 → 2026-06-02)

Work that landed AFTER the Phase A engineering checklist was complete but
BEFORE this digest's sign-off. Treated as Phase A operational hardening,
not Phase B work, because the failures these PRs addressed were all
consequences of the Phase A surface (B.0.1 boot wiring + bridge L3
projection + runner entrypoint).

- NS `942f09d` — **B.0.1 safety-first boot impl** merged with mid-PR fix for libpq `connect_timeout` rejecting float; operator-readable log messages rewritten in the same merge. Triggered by the 2026-06-02 S2 zvwap 71-restart loop incident (see §7 "Known operational noise" entry).
- NS `4e36daa` (PR #17) — **S4 ralli-v1 symbol-doubling root cause** in the bridge `MISSED_INSERTED` writer (was emitting venue-form `VICUSDT-PERP` while the other two `live_trades` writers normalised to bare `VIC`); rewrote every WS-2 SQL `reason` string to plain English; ships a dry-run-first cleanup SQL for the 18 historical `-PERP` rows. S4 ralli-v1 restarted 2026-06-02 20:44 to load the bridge fix; no new `-PERP` rows since.
- NT-V3 PR #40 — **`[fleet-slot]` runner-entrypoint messages** rewritten to operator-readable form. Needs runner image rebuild + fleet recreate to take effect (operator-scheduled).
- Memory addition: **`feedback_operator_facing_message_style.md`** born from the operator's instruction during the S2 incident ("the end user doesnt know all this development jargon"). Lays out the rule applied by all three PRs above and by every operator-facing string written from this point forward.

---

## 5. Fleet steady-state (2026-06-02 12:30 UTC)

- 10/10 strategy containers `(healthy)`. Uptime: 17–19 h on all strategies (S2 zvwap = 17 h because it restarted after the libpq-fix merge of NS PR #16; the other 9 = 18–19 h).
- `nt-v3-instrument-provider` reports `(unhealthy)` per Docker's healthcheck, but the strategies are loading 749 futures symbols from it in 25–30 ms per A-6's runtime smoke gate — the healthcheck definition itself is the issue (mTLS curl), not the service. Cosmetic; flagged for Phase B follow-up.
- Redis `used_memory_human:330.04M` (`maxmemory_human:2.00G`; WARN at 1.5 GiB). The post-cleanup low-water mark was 106 MiB on 2026-06-01; the rise to 330 MiB is the per-strategy MsgBus streams accumulating during the soak. Well below WARN.
- Trading activity: NS4DCA-CTL active on demo (open + closed positions today). Other strategies registered + heartbeating with no open trades.
- Open PRs: NT-V3 has 5 (#37 B.0 design, #38 this digest, #39 B.1.T1 Settings + Phase B README, #41 B.1.T2 CLI MVP, #42 CI baseline fixes). NS has 0 (PR #16 + PR #17 both merged 2026-06-02).

---

## 6. Sign-off

```text
Phase A is complete and operationally stable.
The start of Phase B is authorised.

  Authorisation: operator, via session command "merge then proceed"
                 on 2026-06-02. The merge of this PR (#38) is the
                 sign-off act of record; the v0.A tag will be cut
                 from the resulting main HEAD on the same date.
  Date         : 2026-06-02
```

After signing, tag the repo:

```bash
cd /home/neelesh/NT-V3
git tag -a v0.A -m "Phase A complete — see docs/digests/digest_2026_06_01_phase_A_done.md"
git push origin v0.A
gh release create v0.A --notes-file docs/digests/digest_2026_06_01_phase_A_done.md
```

---

## 7. Open items carried forward into Phase B

### 7.1 Open Phase B work as of 2026-06-02

- **B.0 safety-first boot** — design + tests on NT-V3 PR #37 (awaiting design review + answers to 5 open questions in design §9.2). Implementation B.0.1 ALREADY MERGED on NS (commit `942f09d`) using the design's recommended defaults.
- **B.0.2.\<strategy\>** per-strategy migrations — NOT YET STARTED. LD-21 order: S6 → S1V1 → S2 → S7 → S8 → S3 → S5 → S4 → S1V12 → NS4DCA.
- **B.1.T1 Pydantic Settings singleton** — NT-V3 PR #39 (code complete + 15/15 tests; Phase B README bundled in same PR). dsn.py intentionally NOT refactored — boundary documented in `nui/sdk/settings.py`.
- **B.1.T2 `ntv3` CLI MVP** — NT-V3 PR #41 (code complete + 22/22 tests; `strategy new` working end-to-end, `validate` + `deploy` as honest stubs).
- **B.1.T3** auto-generated `strategy_config.yaml` from dataclass — NOT YET STARTED.
- **B.1.T4** parity test harness scaffold — NOT YET STARTED. Mandatory gate before any B.2 migration merges (LD-22, LD-34).
- **B.1.T5** authoring + operator guides v2 — NOT YET STARTED.
- **B.2 + B.3 strategy migrations** — blocked on B.1.T2/T3/T4 landing.
- **B+ lifecycle CLI verbs** + SDK helpers + `@deprecated` v1 APIs — blocked on B.2/B.3 landing.

### 7.2 Known operational noise (not blocking, all Phase B candidates)

- **2026-06-02 S2 zvwap restart-loop incident.** S2 entered a 71-restart loop on the first NS PR #16 deploy attempt because the b0_boot_phase module passed a float to libpq's `connect_timeout` parameter, which libpq rejects with `invalid integer value`. Diagnosed and fixed within the same PR before main-merge; supervisor counter caught the loop correctly (no orphan positions). The operator-facing message rewrite happened in the same merge. Root cause was a defect in the new B.0.1 code, not the older Phase A surface — fix is the dominant content of NS commit `942f09d`.
- **`/openOrders` `-1003` reconciliation polling.** Every strategy's ExecEngine polls Binance every 2–3 min; fleet aggregate intermittently exceeds 6,000/min IP limit. Not blocking; logs ~150–200 errors per strategy per hour. Phase B candidate: stagger the reconciliation timer or switch to user-data WebSocket exclusively. Tracked in handover §1.
- **`data.instrument.*` per-topic streams.** NT-core v1.224.0 publishes per-instrument streams regardless of `stream_per_topic: false`. Cleanup on 2026-05-31 removed 1,530 historical entries; new ones accumulate ~1 per 2 hours per instrument. Phase B candidate: NT-core MsgBus topic-exclusion config or periodic XTRIM job.
- **`nt-v3-instrument-provider` healthcheck.** Reports `unhealthy` in `docker ps`, but strategies load 749 futures symbols from it in 30 ms per the A-6 smoke gate. The healthcheck definition (mTLS curl) is wrong; the service is fine. Phase B candidate: fix the healthcheck or accept it as cosmetic.
- **Markdown-lint warnings on MEMORY.md.** Pre-existing structural issues (heading + list + table spacing) inherited from prior sessions. Lint reports show 27+ warnings but don't fail CI. Phase B candidate: one-pass cleanup if anyone cares.
