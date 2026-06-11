# Plan 14 — DB Schema Rationalization ("simple, robust, precise, fast")

> **Status:** PLAN (design) — surfaced 2026-06-11 from the Re-Arm rebuild probe
> (Plan 13), which revealed the live DB has **87 tables** mixing three schemas.
> Goal: a **simple, robust, precise, fast** database. Governed by `CLAUDE.md`
> §1 (2×2) / §5 (anti-drift, esp. rule 4 delete-in-same-PR + rule 9
> capture-before-destructive) / §6. Status SoT: `00_INDEX.md`.
> **Nothing here is executed without per-item audit + operator sign-off.**

---

## 0. The finding (evidence)

The live DB holds **87 tables / 6.69 GB**, from THREE distinct owners:

| Owner | Count | Notes |
|---|---|---|
| **NautilusTrader core engine** (`PostgresCacheDatabase`, runtime-created) | 30 | 16 trading-cache (`account`/`order`/`order_event`/`position`/`trade`/`instrument`/`currency`/`trader`/`strategy`/`bar`/`quote`/`signal`/`client`/`custom`/`general`/`account_event`) + **14 DeFi/DEX** (`block`/`pool*`/`token*`/`chain`/`dex`) — **all 0 rows** (we don't trade DeFi) |
| **NT-V3 system** (our `postgres/init/`) | 57 | ~23 with data, ~28 empty (mix of runtime-populated + dead) |

`init/` defining only 57/87 is **correct** — nautilus owns + recreates its half on engine boot. The complexity is real, though: **~50 of 87 tables are empty**, and there are name collisions across the owner boundary.

## 1. Target architecture (87 → ~30–35)

Four properties, mapped to concrete moves:

- **SIMPLE** — collapse the event/log sprawl (15 tables → 1) + drop dead tables.
- **PRECISE** — one owner per schema; kill name collisions (`instrument` vs `instruments`, `order_event` vs `order_events`, `strategy` vs `strategies`, `audit_log` vs `nui_audit_log` vs `timestamp_audit_log`).
- **ROBUST** — clean ledger (Plan 13), immutable audit kept separate, fail-closed safety state, retention on every high-volume table.
- **FAST** — disk-bomb gone (F-001), hot paths indexed (F-005), nightly retention (F-006), a smaller catalog (lighter autovacuum/planning).

### 1a. DROP — confirmed dead (0 rows + 0 real code refs)
`backtest_runs`, `backtest_results`, `backtest_trades`, `calibration_history`,
`capital_pool_log`, `ml_ekf_states`, `position_adjustments`, `risk_events`
(8 tables, evidenced 2026-06-11). Candidates pending a closer ref-audit:
`commands` (vestigial vs `nui_commands`), `audit_log`/`timestamp_audit_log`
(vestigial vs `nui_audit_log`), `ab_test_results`, `order_book_snapshots`.
**KEEP** the empty-but-referenced runtime tables (`fills`, `instruments`,
`risk_state`, `pair_locks`, `reconciliation_log`, `position_snapshots`,
`strategy_state`, …) — they populate when the fleet runs.

### 1b. CONSOLIDATE — the event/log sprawl (the biggest win)
~15 narrow event/log tables → **one partitioned `events` table**
`(id, ts, category, type, strategy_id, severity, payload JSONB)`, time-partitioned,
with F-006 retention. Fold in: `strategy_events`, `nui_strategy_events`,
`notification_events`, `component_state_log`, `regime_log`, `command_log`,
`cache_integrity_log`, `signal_events`, `health_events`, `risk_events`,
`reconciliation_events`, `position_check_events`, `instrument_status_log`,
`timestamp_audit_log`. **Keep separate:** `nui_audit_log` (hash-chained,
immutable, REVOKE ALL — compliance, must NOT be merged) and `nui_logs`
(high-volume raw app log — evaluate). JSONB + a `(category,type,ts)` index
preserves every current query while collapsing 15 schemas to 1.

### 1c. CONSOLIDATE — command + capital tables
- `nui_commands` (keep, active) + retire `command_log`/`commands` (history → `events`).
- `capital_pool` + `capital_pool_config` → one `capital_pool` (config as columns/JSONB); drop `capital_pool_log` (dead).

### 1d. NAMESPACE — separate the engine from us
Point nautilus `PostgresCacheDatabase` at its own PG schema (`nautilus.*`) so the
30 engine tables stop sharing `public` with ours. This makes ownership explicit,
removes every name collision, and makes "init defines OUR schema; engine owns its
own" structurally true. (Investigate the nautilus cache-schema config; if the
engine can also be told to skip its DeFi schema, the 14 dormant DeFi tables go too.)

### 1e. INVESTIGATE — parallel-to-engine duplication (do NOT drop yet)
We maintain `live_trades`/`order_events` in parallel with nautilus's
`order`/`order_event`/`position`/`trade`. Assess whether ours can become VIEWS
over the engine tables (single source of truth) — high value but higher risk;
needs its own audit. Flagged, not scheduled.

## 2. Execution phases (each under the 8-step / 2×2; capture-before-destructive)

- **S0 — Ledger fix (do first, cheap, non-destructive):** reconcile the live
  `schema_migrations` (37 drifted rows) to the 41 disk files in a txn (re-run the
  idempotent tail-INSERTs + delete rows for files no longer on disk), after a
  backup. Solves the immediate trust problem; orthogonal to the rest. (Plan-13
  Phase 1 already proved fresh-init works for the DR path.)
- **S1 — Full inventory + classify:** every table → owner / rows / real code refs
  / retention / keep-drop-merge verdict. One evidenced spreadsheet; operator signs the drop+merge lists.
- **S2 — Drop dead:** the S1-confirmed dead tables, delete-in-same-PR (rule 4), each with a rollback and a "0 refs / 0 rows / not in any view" proof.
- **S3 — Unify events:** create `events` (partitioned) → rewrite write-sites → backfill from the 15 olds → cut reads over → drop olds. Behavioural parity tests.
- **S4 — Consolidate command/capital tables.**
- **S5 — Namespace nautilus** (engine schema config) + resolve collisions.
- **S6 — Deploy the clean schema** via the Plan-13 fresh-init path (or fold into the actual Re-Arm). Re-run the replay gate → clean ledger == file count on the slimmed set.

## 3. Acceptance / definition of done
- Table count materially reduced (target ~30–35) with a per-table evidenced verdict; **zero behavioural regressions** (every former query proven against `events`/consolidated tables).
- One owner per schema; no name collisions; `nui_audit_log` immutability intact.
- Fresh-init replay gate green on the slimmed schema; ledger == file count.
- DB size + autovacuum/plan footprint measurably lower (with before/after numbers).

## 4. Non-goals / guardrails
- Do NOT touch nautilus-engine table *definitions* (we don't own them) — only where they live (schema) and whether DeFi is created.
- Do NOT merge `nui_audit_log` (immutable/hash-chained).
- No table dropped without S1 evidence (0 rows AND 0 refs AND not in any view/trigger) + operator sign-off + same-PR rollback.
- Capture before any destructive drop (rule 9); the verified dump `backups/pre_rearm_20260611_141600Z.dump` is the current anchor.

## 5. Relationship to other plans
- **Plan 13** (init-replay fix) is the prerequisite that makes any rebuild/redeploy of the slimmed schema safe. S0 (ledger fix) can proceed immediately.
- This is the **complexity-reduction** the redesign exists for — the table sprawl IS the complexity. Slots alongside Phase B/C; does not change the M-milestone order.

## 6. ★ RETURN TO TRACK (hook back to the original plan)
This is a **bounded DB-cleanup branch** off the main redesign. The chain is:
**Plan 13 (init-replay fix, P1 done)** → **Plan 14 (this — schema rationalization)** → **resume the fixed milestone order at M5 (B-006 S6 first deletion) / Re-Arm (M6)**.
- S0 (ledger fix) removes the immediate trust problem and is independent of the rest.
- S1–S6 can run in parallel with M5 prep where surfaces are disjoint, but **no DB drop/merge blocks on M5**, and **M5/Re-Arm do not block on S2–S6** — the only hard dependency is that a *redeploy* of the slimmed schema (S6) reuses the Plan-13 fresh-init path.
- On completion (or at any pause): the single resume pointer is `00_INDEX.md` dashboard → lowest open milestone = **M5**; `CLAUDE.md` §6 + tracker memory carry the explicit "back on track → M5/Re-Arm" line. Update all three when this branch closes or pauses.
