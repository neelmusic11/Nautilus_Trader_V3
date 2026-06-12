# Phase C — DEFERRED (not scheduled)

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6.

## Execution header
- **Status:** DEFERRED. Do NOT schedule any Phase C work. Reopen only if a §8.2 trigger condition fires AND a fresh audit approves it AND a new signed decision is recorded.
- **Locked decisions:** LD-13…LD-16, LD-25 (partial), LD-26…LD-28 — preserved for forensic record (carried below).
- **Why retained:** keeps the deferred scope + trigger conditions in context so it is neither lost nor accidentally started.

---

## Carried verbatim from canonical master — Phase C LD ledger (§3.5) + Phase C deferred spec (§8: deliverables, trigger conditions, deferred LDs, pointer)

### 3.5 Phase C — DEFERRED (LD-13 … LD-16, LD-25 partial, LD-26 … LD-28)

These LDs are NOT scheduled but remain valid IF C is revisited per §8 trigger conditions. Listed here for forensic record:

- **LD-13** Strategy spec format YAML over TOML — deferred (B+ keeps Pydantic v2 dataclass + auto-YAML overlay; no `strategy.yaml`).
- **LD-14** 2 files per strategy (`strategy.yaml` + `signal.py`) — deferred (B+ keeps 4 files: `config.py` + `NT.py` + `STRATEGY.md` + `__init__.py`).
- **LD-15** Adapter sunset Month 6 — deferred (no `LegacyStrategyAdapter` exists in B+; v1 = v2 at B+-done).
- **LD-16** Pure Python async-first SDK — deferred (no new SDK; B+ helpers are thin wrappers around Phase B composed services).
- **LD-25** Full CLI subcommand surface — **partially shipped in B+**: `ntv3 strategy {new/validate/deploy/restart/pause/resume/logs/force-exit/status}` (LD-B+1), `ntv3 dev <strategy>` (LD-B+4). The `ntv3 {system,db}` families are deferred unless C is revisited.
- **LD-26** One-router-at-a-time manager port — deferred (manager remains as 6-router carved monolith from Phase A; no v2 manager).
- **LD-27** Shared PG schema during C — deferred (no v2 schema; live_trades/order_events/metadata unchanged).
- **LD-28** v1 deprecation policy — **partially shipped in B+** via LD-B+3 (`@deprecated` warnings); the hard-removal at adapter sunset is deferred.



<!-- ───────── carried section ───────── -->

## 8. Phase C — DEFERRED (not scheduled)

Per `08_phase_b_endpoint_analysis.md §5 + §7`, Phase C is deferred indefinitely. It is NOT a committed deliverable. The plan ends at B+ unless one or more trigger conditions fire that justify revisiting.

### 8.1 What Phase C would deliver IF revisited

- **Single-file declarative spec** (`strategy.yaml` + `signal.py`) — 4 files → 2 (LD-14).
- **Strategy class shrinks** from B+'s ~700-900 LoC → 200-500 LoC (LD-14 + LD-16).
- **New SDK** (~3,000 LoC) absorbing lifecycle, gates, risk, execution (LD-16; pure Python, async-first).
- **New bridge** (~2,000 LoC) replacing current `strategies/shared/nui_bridge_actor.py` (LD-27 — shared PG schema).
- **New manager** (~1,500 LoC) replacing current `nui/manager/` (LD-26 — one-router-at-a-time port).
- **LegacyStrategyAdapter** (~600-1,000 LoC) for transition; hard sunset at C's Month 6 (LD-15).
- **Maintenance recovery:** +290 hr/yr post-C (vs B+'s +175 hr/yr from A; cumulative +470 hr/yr). Source: `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §4.3`.
- **Time-to-first-stable-trade:** B+'s ~1 day → <1 hour (LD-25, LD-40 C-1 acceptance).

### 8.2 Trigger conditions to revisit C

Per `08_phase_b_endpoint_analysis.md §7`:

| Trigger | Threshold |
|---|---|
| Strategy addition velocity rises | ≥10 new strategies/year for 2 consecutive years (the +290 hr/yr maintenance win starts paying back within a year) |
| Operator team grows | ≥2 dedicated operators (CLI-primary surface starts to matter for parallel work) |
| v1 stack accumulates new tech debt | The composed-service helpers (B+.2) start needing breaking changes; the deferred SDK rewrite becomes cheaper than continuing to patch |
| Strategy class LoC reduction becomes strategically valuable | E.g. the team wants to host an external contribution model where <100-LoC strategies are a published API |
| Mixin shim retirement window opens | At B+-done, the deprecated re-exports stay 1 release for compat (LD-B+3); if you want to retire them entirely AND simplify helpers, C is the natural next step |

If none of these triggers fire within 2-3 years of B+-done, C is probably never needed.

### 8.3 Deferred LDs (preserved for forensic record)

The original A→B→C plan committed to these LDs that are now deferred:

- **LD-13** Strategy spec format YAML over TOML — deferred (not in B+; dataclass+overlay retained).
- **LD-14** 2 files per strategy — deferred (B+ keeps 4: `config.py` + `NT.py` + `STRATEGY.md` + `__init__.py`).
- **LD-15** Adapter sunset Month 6 — deferred (no adapter in B+; v1 = v2 at B+-done).
- **LD-16** Pure Python async-first SDK — deferred (no new SDK in B+; helpers wrap composed services).
- **LD-25** Full CLI subcommand surface — **partial in B+**: strategy verbs (B+.1) shipped; system/db verbs deferred; dev verb shipped via B+.4.
- **LD-26** One-router-at-a-time manager port — deferred (manager remains 6-router carved monolith from Phase A).
- **LD-27** Shared PG schema during C — deferred (no v2 schema; live_trades/order_events/metadata unchanged).
- **LD-28** v1 deprecation policy — **partial in B+**: `@deprecated` warnings ship via B+.3; hard-removal at adapter sunset is deferred.

### 8.4 Pointer to original A→B→C plan for full Phase C scope

The full Phase C plan (16 weeks; ~80 dev-days; SDK+bridge+manager rewrite; 10 native migrations; adapter sunset Month 6) is preserved in `COMPLEXITY_REDESIGN_PLAN_2026_05_20.md §6` as forensic record. **Do not execute it from this plan**; if C is revisited, the engineer re-reads that section, applies any updated audit findings, and proposes a fresh execution plan for user sign-off.

---

