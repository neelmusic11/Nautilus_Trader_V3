# Phase B+ done — digest 2026-06-23

**Status:** DRAFT — agent-prepared per operator direction. Operator review +
sign-off line at §6 is required before tagging `v0.B+`.

**Window covered:** 2026-06-19 (`v0.B` cut; Phase B signed) →
2026-06-23 (BP-005 `ntv3 dev` merge-ready; Phase B+ code-complete).
**Repos:** NT-V3 (`neelmusic11/Nautilus_Trader_V3`) + Nautilus_Strategies
(`neelmusic11/Nautilus_Strategies`).
**Canonical plan:** [`docs/dev_plan/05_PHASE_BPLUS.md`](../dev_plan/05_PHASE_BPLUS.md) §6.
**Entry tag:** `v0.B` · **Exit tag:** `v0.B+`.

> **Scope.** Phase B+ is ergonomic polish on the now-composed fleet — no new
> SDK/bridge/manager, every item opt-in and per-PR-revertable. Nothing in B+
> touches live trading; the live fleet was never redeployed for a B+ item.

---

## 1. TL;DR

Phase B+ — *full lifecycle CLI · SDK helper extraction with net deletion ·
v1-mixin retirement · local dev loop* — is **code-complete**. All five items
landed on `main`:

- **BP-001** read-only lifecycle CLI (`list`/`status`/`logs`) — merged.
- **BP-002** mutating lifecycle CLI (`restart`/`pause`/`resume`/`force-exit`)
  wired through the Phase 15 ingress + lifecycle — merged (#82).
- **BP-003** SDK helpers: the service-binding **forwarder mixins**
  (`PositionMetadataForwarder` / `OrderEventLogForwarder` / `RiskGateForwarder`)
  — all 6 strategies + demo scaffold on them, ~−1100 shim lines + −506 dead
  `gates.py` for a ~280-line module; LD-22 parity-proven — merged (#83/#84).
- **BP-004** v1-mixin **retirement** to `retired/` + the `NT004` lint blocking
  new live imports of the 4 mixins — merged (#85). The net-deletion payoff.
- **BP-005** `ntv3 dev` local offline runner + hot-reload + the `s99-demo`
  worked example — merge-ready (NT-V3 #95 + NS #60, this digest's session).

---

## 2. Acceptance criteria scorecard (Phase B+ §6.6)

| #    | Criterion | Status | Proof on `main` |
| ---- | --------- | ------ | --- |
| B+-1 | Full CLI surface (`new/validate/deploy/restart/pause/resume/logs/force-exit/status`) | ✅ DONE | `ntv3 strategy --help` shows all verbs; BP-001 (#73) + BP-002 (#82) + their wire tests. |
| B+-2 | SDK helpers reduce strategy LoC (net deletion) on PoC strategies + LD-22 parity | ✅ DONE | BP-003 (#83/#84): all 6 strategies on forwarders, LD-22 byte-identical parity gates green; ~−1100 shim lines net. |
| B+-3 | v1 APIs deprecated/retired; CI lint `NT004` active | ✅ DONE | BP-004 (#85): 4 mixins + frozen oracles → `retired/` (off CI); `tools/ruff_rules/nt004_no_v1_imports.py` wired into `ci.yml`, blocks new live imports. |
| B+-4 | `ntv3 dev <strategy>` runs locally with hot-reload, <60s cold start; documented in the authoring guide | ✅ DONE | BP-005 (#95/#60): `ntv3 dev s99-demo --once` cold-starts ~0.7s, streams bar-by-bar gate/entry/exit, hot-reloads on save; `STRATEGY_AUTHORING_GUIDE.md` §10. Offline-only (no PG/NUI/manager/network/role). |
| B+-5 | KPI snapshot at B+ done (median follow-up commits ≤ 2; failure families ≤ 2) | 🟡 calendar/observation-gated | No new strategy added since the fleet froze for migration; measured on the next add via `scripts/kpi/`. Carried (same status as B-5). |
| B+-6 | `STRATEGY_AUTHORING_GUIDE.md v2.1` + `OPERATOR_GUIDE.md v2.1` shipped | ✅ DONE | Authoring guide v2.1 (§6 BP-003 composition, §10 BP-005 dev loop); Operator guide v2.1 §5a (BP-002 mutating verbs). |

**Summary:** 5 ✅ · 1 🟡 (KPI calendar-gated, identical to Phase B's B-5 — not a B+ blocker).

---

## 3. Discipline record (§1 2×2 + §5 anti-drift)

Every B+ item ran the §1 2×2 (2 code review + 2 adversarial + human checkpoint;
CRIT/HIGH block merge). Notable:

- **BP-002** R1 found 1 CRIT (`--tradeid all` close-all bypass) + 2 HIGH; R2 clean.
- **BP-003** caught a real CRITICAL in the demo migration (`_sl_observe_close`
  AttributeError on every bar); R2 clean.
- **BP-004** R1 = 1 CRIT + 3 HIGH + 5 MED (all fixed); R2 fresh-eyes 0 CRIT/HIGH.
- **BP-005** R1 (2 lenses) = 0 CRIT / 5 HIGH / 6 MED / 6 LOW → all fixed; R2 = 0
  new CRIT/HIGH, 1 MED regression (log-level allow-set) fixed. The HIGH set
  included a genuine crash (uncatchable SIGABRT on a bad `--log-level`), a
  signal-miss bug in `s99-demo`, and four test-honesty fixes (the
  hot-reload/gate/multi-symbol/contract tests were proxies or tautologies).

Anti-drift: BP-003/004 are the net-deletion spine (rule 4/5 — the v1 path was
removed, not left alongside). BP-005 adds new dev-only tooling (not an
abstraction over existing code) + a small offline example; the deliberate
duplication of the research backtest engine-setup is documented, not silent.

---

## 4. What is NOT in Phase B+ (carried forward)

Post-B+ work, each gated on `v0.B+` (priority order): **Phase G** (WS-exclusive
reconciliation / the −1003 durable fix; G-LD-1 subaccount decision; folds in the
S3 WS-reconnect-subscribe race) → **Track 3** (ghost-position prevention; C3
S7/S8/NS4DCA audits + C4) → **Phase D** (safety-first boot) → **DB security tail**
(SEC-002/004 RLS + SEC-003 NOTIFY reduction + SCH-007 NUMERIC dual-write) →
**Phase H** (portfolio_stats cold-archive). Re-Arm-coupled / parallel: DB Plans
13/14 (S5 `nautilus.*` namespace + S3 events cutover); LD-RD-2 S2/S3
retire-or-rebuild. Maintenance-window: DB ledger 44/45/46 apply.

---

## 5. Tags + references

- Entry: `v0.B` (2026-06-19). Exit: `v0.B+` (to cut on sign-off below).
- PRs: BP-001 #73 · BP-002 #82 · BP-003 #83/#84 (+ NS #49/#50) · BP-004 #85 ·
  BP-005 #95 (+ NS #60).

---

## 6. Operator sign-off

Phase B+ acceptance (§6.6) is met (5 ✅ · 1 🟡 calendar-gated). On sign-off,
cut `v0.B+` per LD-41 and proceed to Phase G at the next sprint boundary.

- Reviewed by: operator (neelmusic11) — approved 2026-06-23  Date: 2026-06-23
- `v0.B+` cut: ☑ (2026-06-23)    Notes: BP-001..005 merged; KPI (B+-5) carried
  as calendar-gated, identical to Phase B's B-5. Proceeding to Phase G.

**Status update:** DRAFT → **SIGNED 2026-06-23.**
