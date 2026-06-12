# Phase E — Chronic Zero-Trades Resolution (parallel workstream)

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6.

## Execution header
- **Status:** active parallel workstream. E.2 committed (runtime proof owed); E.1/E.3/E.4/E.5 open. Items feed migration baselines, so they must resolve before the affected strategies migrate.
- **Milestone:** parallel with M1–M4; E-002 runtime proof and E-003 land at Re-Arm under blackout.
- **Depends on:** RC-001 (E-003 must follow the healthcheck fix to separate false health from real `-1003`); F-002 (E-002 risk-state); M0 capture (E-003 `-1003` evidence).
- **Related — `-1109` userDataStream cap (Expanded Scope §E3):** distinct from `-1003`; per-account ≈8 concurrent futures streams; gates the Re-Arm restart sequence and couples with Phase G design. Carried in `00_INDEX.md` active layer + `10_PHASE_G.md`.
- **Locked decisions:** the §7.6 Phase E spec; rule 1 (Done = runtime artifact — E-002 needs a restart-survival capture, not just a unit test).
- **Definition of Done (phase):** per item — E-001 candidate-filter/calibration has a tested expected outcome (backfill/relax/hybrid with behavioural disclosure); E-002 pause survives restart in runtime; E-003 real `-1003` evidence remains after healthcheck fix OR item closed; E-004 per-strategy gate truth table (code gate↔config key↔active/no-op↔expected backtest state); E-005 NT fill → `record_open` → `live_trades` row regression for S5/S8 + strategy-id uniqueness.
- **Kill criterion:** do not "fix" `-1003` with another retry wrapper until the real egress/rate source is proven (E-003).
- **Per-item loop:** 8-step + 2×2 review + human checkpoint. Strategy-touching E work uses the §4 migration ceremony.

## Items (status in 00_INDEX dashboard)
E-001 S1/S6 history · E-002 pause persistence runtime proof · E-003 `-1003` vs health · E-004 gate truth table · E-005 Elliot writer gap.

### ▶ Track-2 C3 audit inputs (2026-06-12 — memory `project_audit_c3_c4_2026_06_12.md`)
The C3 audit (S7/S8/NS4DCA) directly advances several Phase E items:
- **E-005 (S5/S8 writer gap) — PARTIALLY CLOSED.** S8 audit found the writer path is **intact** (entry→`record_open`, exit→`log_trade_close`; fails LOUD if `/app/sdk` missing — no silent gap). The S5/S8 **strategy-id commingling is RESOLVED** (S5 class renamed `ElliotV5HO_30m_NTStrategy`; S8 NT id `ElliotV5HO_NT-None` — distinct; no other deployed `ElliotV5HO_NT`). What REMAINS for E-005: the fleet **NT-id↔nui-id namespace split** (cache key `ElliotV5HO_NT-None` vs DB key `s8_elliotv5ho_5m_binance_nt`) — defeats strategy-scoped kill/recon queries; a shared fix, not S8-specific. Verify the fill→`live_trades` regression at Re-Arm.
- **E-004 (per-strategy gate truth table) — DATA LANDED.** C3 confirmed `reg_v11_enabled:false` on S7/S8/S11 (the RC-003 Re-Arm baseline), so the REG-V11 ~365d-warmup silent-no-trade is INERT on those; BUT **arch/STRATEGY docs falsely claim REG-V11 ON** on all three (operator-facing false-safety — fold into the truth table). S8 g1 (~200d) / g9 (~30d) and S7 short-pair-EMA (~100d) are live-only warmup gates that fail-open then flip — the per-strategy gate-warmup column.
- **E-003 (`-1003`) — Phase G now owns the durable fix.** The no-reject-cooldown retry loop (S7/S8/S11, and S3's storm-feeder) is folded into Phase G §G.1 as a per-(symbol,strategy) cooldown primitive. E-003 remains the *evidence* gate (real `-1003` after RC-001).
- **E-001 (S6 history) — feeds LD-RD-2.** S6 is MINOR-DRIFT with sizing D1/D2/D3 still owed operator adjudication before its migration baseline.

---

## Carried verbatim from canonical master — Phase E spec (§7.6); PART 3 Phase-E table + per-item detail (E-001, E-002, E-003, E-005, with E-004 under B-003/E-004 in `04_PHASE_B.md`)

### Phase E

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| E-001 | S1/S6 history/filter decision | Open | Decide policy before S1/S6 migration baselines. |
| E-002 | Pause persistence runtime proof | Code exists, runtime proof missing | Validate restart behavior after risk persistence work. |
| E-003 | Binance `-1003` vs sidecar health | Open | Fix sidecar false health first. |
| E-004 | Per-strategy gate truth table | Open | Build code+config truth before migrations. |
| E-005 | S5/S8 Elliot writer gap | Open | Trace fill path before Elliot migrations. |



<!-- ───────── carried section ───────── -->

### E-001 - S1/S6 History and Filter Policy

Nautilus cross-check: Nautilus data catalog/backtest can help validate history requirements, but the policy is strategy-specific. Revalidate current candles depth and S1/S6 config/code. Pick one: backfill, relax, or hybrid. Any relax is a behavioral change and requires disclosure plus parity/backtest comparison.

### E-002 - Pause Persistence Runtime Validation

Pre-fix audit: E.2 code exists in `nui/sdk/client.py:490`, `:716` per audit. Validate restart behavior with a demo strategy after F-002 risk persistence is understood. Do not conflate pause state with risk halt state.

### E-003 - Binance `-1003` vs Health

After RC-001, collect fresh logs for S3/S5/S8 and sidecar. If `-1003` remains, decide operator-side network/key/proxy/limit plan. Do not solve with another retry wrapper until the actual egress/rate source is proven.

### E-005 / ST-002 - Elliot Fill-to-`live_trades` Writer Gap

Nautilus cross-check: Start from native `OrderFilled` and strategy ID/event fields. Trace from S5/S8 fill callback to bridge/writer `record_open` and `live_trades`. Do not add a second writer. Add fill-to-row regression and strategy-id uniqueness proof.

### CR-003 - `live_trades` Writer Ownership

Pre-fix audit evidence: `pg_trade_writer.py`, `pg_healer.py`, manager `trades.py`, and manager `admin.py` all mutate `live_trades`; tests allow exceptions. After F-002/F-003/E-005, re-audit writers and mark canonical writer plus constrained admin/healer exceptions. Update tests to prevent new uncontrolled writers.



<!-- ───────── carried section ───────── -->

### 7.6 Phase E — Chronic Zero-Trades Resolution (NEW 2026-06-06, parallel workstream)

> Phase E is a separate parallel workstream, not a sub-phase of Phase D. The §7.6 numbering reflects insertion position in this doc, not parent-child relationship. The canonical Phase E doc is at memory `project_phase_e_chronic_zero_trades.md` — read that first for the detailed sub-phase breakdown, sequencing rationale, and per-strategy investigation references.

**Source incident.** P7-K session 4 (2026-06-06) discovered that 6 of 10 fleet strategies have never produced a live trade. Background-agent investigation surfaced a 4-layer root-cause stack:

- **H1 PG candles depth ≪ filter thresholds.** PG `candles` table has only ~6 months of history (oldest 2025-12-01). S1V1C / S1V1_2 `min_history_months: 12` filter drops 548/548 candidates. S6 ATV11 calibration produces `longs=0 shorts=0` due to insufficient per-symbol prior bars. Affects S6, S1V1C, S1V1_2.
- **H2 In-memory `_paused` flag with no persistence.** `nui/sdk/client.py:75` declares `_paused: bool = field(default=False, init=False)`. kill_switch_daemon fired 70 PAUSE_ENTRIES between 2026-06-03 and 2026-06-04 with zero RESUME_ENTRIES. Strategies that haven't restarted since (S6, S1V1C, S1V1_2, S2, S7, S8) remain paused; ones that have restarted (S4, NS4DCA) reset to unpaused on init. Affects all 6 silent strategies.
- **H3 Binance `-1003` rate limit on shared egress IP 92.96.40.138.** S3 wedged at `_connect`; S5/S8 reconciliation broken. Chronic per prior memory notes. Affects S3, S5, S8.
- **H4 Per-strategy gates.** S8 G1 BTC-bull (currently BEAR, gap=-10.09% vs SMA200) blocks long entries; S6 calibration `passes_liquidity_filter` thresholds; S5 startup_bars=400 warmup; S7 phantom-position noise. Plus a separate finding: `ElliotV5HO_NT-000` has 17 NT-core FILLED orders but ZERO `live_trades` rows — silent bridge/writer gap.

**Sub-phases (5, all parallel-shippable):**

| Sub-phase | Scope | Estimated effort | Dependencies |
|---|---|---|---|
| **E.1** PG candles backfill OR strategy filter relax | One-shot 12-month backfill via Binance REST + verify updater continues forward (E.1.a); OR yaml relax `min_history_months: 12 → 6` for S1V1C/S1V1_2 (E.1.b); OR hybrid (E.1.c) | 1-2 days | Independent |
| **E.2** PAUSE/RESUME persistence | PG-backed or Redis-backed `is_paused` state. Read on `__init__`, write on PAUSE/RESUME. Default-deny vs default-allow operator decision | ~1 day | Independent |
| **E.3** -1003 IP-cluster partitioning | Per-strategy API key rotation OR proxy-pool OR Binance limit-lift request OR strategy API-rate-reduction | 1-2 weeks (operator-side venue/network) | Independent |
| **E.4** Per-strategy gate validation | Audit S6 calibration thresholds, S8 G1 BTC-bull, S5 warmup, S7 phantom-position noise against backtest expectations | 1 week | Partially gated on E.1 |
| **E.5** ElliotV5HO_NT-000 commingled + live_trades writer gap | (a) Per-instance NT-core strategy_id override for S5/S8 (currently auto-mints same `ElliotV5HO_NT-000` from class name). (b) Trace why S8's 17 NT-core fills don't reach `record_open` | ~2 days | Independent |

**Recommended kickoff:** E.2 first (cheapest unblocker) → E.1.b in parallel (relax filters as quick win + behavioural-change disclosure) → E.5.b investigation (writer-gap bug) → E.4 + E.3 + E.1.a longer-term.

**Standing rules** (per [[feedback-feature-fix-methodology]] + `NT-V3/CLAUDE.md §1`):

- Apply the 5-step pre-code analysis loop per sub-phase AND per finding within each sub-phase
- 2×2 audit discipline + human checkpoint + 3-cycle cap on every Phase E PR
- Behavioural tests, not AST-only
- Operator-facing log style: plain English

**Updated workstream view (2026-06-07):**

| Track | Scope | Status | Parallel with? |
|---|---|---|---|
| A | Phase A engineering | SIGNED-OFF (v0.A) | — |
| B | Phase B remainder (B.1.T2.b/c, T3.b/c, T5) | IN FLIGHT | D, E, F, Track 1, Track 2 |
| B+ | Phase B+ items | GATED on B close | (gated) |
| D | Safety-first-boot per-strategy migrations | GATED on B+ signoff | (gated) |
| Track 1 (P7-*) | P7-K S1V1C/S1V1_2/S7 remaining; P7-I follow-ups | ~75% done | B, E, F |
| Track 2 | Per-strategy adversarial audits (9 strategies remaining) | NOT STARTED | B, E, F |
| E | Chronic zero-trades stack (E.1-E.5) | E.2 merged | All above |
| **F (NEW 2026-06-07)** | PostgreSQL hardening (F.1-F.8) — 13 CRIT / 32 HIGH from PG_AUDIT_01 | This section | All above |

---

