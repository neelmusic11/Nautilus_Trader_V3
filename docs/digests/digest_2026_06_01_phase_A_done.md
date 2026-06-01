# Phase A done — digest 2026-06-01

**Status:** DRAFT — agent-prepared per user direction. Operator review +
sign-off line at §6 is required before tagging `v0.A`.

**Window covered:** 2026-04-30 (first Phase A.1+A.2 PR #5 merge) →
2026-06-01 (Phase A engineering + operator smoke gate complete).
**Repos:** NT-V3 (`neelmusic11/Nautilus_Trader_V3`) + Nautilus_Strategies
(`neelmusic11/Nautilus_Strategies`).
**Canonical plan:** [`docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`](../COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md) §4 Phase A.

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

---

## 5. Fleet steady-state (2026-06-01 08:13 UTC)

- 10/10 strategy containers `(healthy)` — 18 h uptime since 2026-05-31 cleanup
- Redis `used_memory_human:106.39M` (`maxmemory_human:2.00G`; WARN at 1.5 G); health-monitor reports `redis.mem within bounds` every 5 min
- Trading activity: NS4DCA-CTL active on demo (2 open + 2 closed positions in 24 h); 9 of 10 strategies registered + heartbeating with no open trades
- 0 open PRs in either repo

---

## 6. Sign-off

> *Operator: replace the placeholder lines below with your signature
> and approval timestamp. Once committed, cut the `v0.A` tag per the
> handover §2 entry-tag command.*

```
Phase A is complete and operationally stable.
I authorise the start of Phase B.

  Signed: ____________________________
  Date  : 2026-06-__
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

These were tracked through Phase A but ship in Phase B per the canonical plan:

- **B.0 safety-first boot sequence** — design memo + test scaffold landing as `b0-research-safety-first-boot` PR (concurrent with this digest); implementation (B.0.1) opens after design review. Closes the unattended-position window from today's 30–60 s to ≤ 5 s.
- **B.1.T1 Pydantic v2 `Settings` singleton** — `nui/sdk/settings.py` (new) + `dsn.py` becomes a thin wrapper.
- **B.1.T2 `ntv3` CLI MVP** — `ntv3 strategy new/validate/deploy`.
- **B.2 + B.3 strategy migrations** in LD-21 order: S6 → S1V1 → S2 → S7 → S8 → S3 → S5 → S4 → S1V12 → NS4DCA.
- **B+ lifecycle CLI verbs** + SDK helpers + `@deprecated` v1 APIs.

The operational noise items (`/openOrders` -1003 cascades, NT-core
per-instrument streams under `stream_per_topic:false`, `instrument-provider`
healthcheck false-positive) are documented in the Phase B+C handover §1
and are Phase B candidates — none are blocking Phase B start.
