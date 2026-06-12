# Milestone 0 (Blackout + Forensic Capture) & Re-Arm Milestone

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6. **LD-RD-1 FULL BLACKOUT is in force.**

## Execution header
- **Status:** ACTIVE — this is the first gate; nothing else starts until M0 capture is written and the freeze is declared.
- **Locked decisions in force:** LD-RD-1 (full blackout), rule 9 (forensic capture before destructive runtime change).
- **Definition of Done (M0):** all capture artifacts written under `docs/sys_docs/_forensics/2026-06-11/`; strategy containers stopped sequentially (operator-confirmed); platform services (PG/manager/data-updater/instrument-provider) up; freeze declared in `00_INDEX.md` dashboard.
- **Kill criterion:** if any live-only bug state (S4 recon, `-1003`, `-1109` cap) cannot be captured before shutdown, STOP — do not shut down; escalate, because the bug becomes unreproducible offline.
- **Re-Arm (M6):** all runtime-soak proofs deferred by blackout land here — rebuild images from pinned bases → reset PG to post-RC-002 schema → reset demo account → sequential evidence-captured restarts respecting the `-1109` ~8-stream cap → per-strategy golden-parity + 1-day soak before each strategy is re-armed for trading.

---

## Carried verbatim from canonical master — §A1 capture, §A2 immediate-10, §A3 Re-Arm, §A4 gate order

## PART 2 — Active Execution Contract

### §A1 — Milestone 0: Blackout + Forensic Capture (DO FIRST, under LD-RD-1)

**Gate to leave Milestone 0:** capture artifacts written under `docs/sys_docs/_forensics/2026-06-11/`, then strategy containers stopped (sequential), platform services left up, freeze declared.

| Step | Action | Reversible? | Artifact |
|---|---|---|---|
| 0.1 | Capture S4 RalliV1: full logs, cache/positions dump, the malformed-JSON payload, `live_trades` rows, `docker inspect`, missing-health-file state (RC-004 repro source). | read-only | `_forensics/2026-06-11/s4_*` |
| 0.2 | Capture `-1003` evidence from S3/S5/S8 + sidecar (E-003 source). | read-only | `_forensics/2026-06-11/rate1003_*` |
| 0.3 | Capture `-1109` userDataStream cap state: which strategies hold the ~8 stream slots, "Invalid account" errors, uptimes (§E3 source). | read-only | `_forensics/2026-06-11/uds_cap_*` |
| 0.4 | Capture whole-fleet per-container health-file + `docker inspect` health snapshot (RC-005 "before" baseline). | read-only | `_forensics/2026-06-11/health_*` |
| 0.5 | **Operator-confirmed** sequential strategy shutdown (platform services stay up); declare freeze. | **needs explicit go** | shutdown log |

### §A2 — The Immediate 10 (offline-provable order under blackout)

Tracked in memory `project_redesign_execution_plan_2026_06_10.md`. Full 8-step detail in PART 3 §7 per ID.

| # | ID | P | Item | Offline now? | Runtime proof |
|---|---|---|---|---|---|
| 1 | RC-001 | P0 | instrument-provider healthcheck (install curl / keep mTLS) | yes | rebuild sidecar offline |
| 2 | RC-002/F-004a | P0 | migration-36 ledger row + EXPECTED_COUNT (resolve missing 37) | yes | test-green |
| 3 | F-004b | P0 | reports.py `opened_at`→`entry_ts` + regression | yes | test-green |
| 4 | RC-003/TV-001 | P0 | sync NT-V3 mixin signature snapshot for NS `_sl_reg_warn_warmup` | yes | CLI tests green |
| 5 | RC-006 | P0 | commit data-updater host-dir provisioning | yes | offline boot smoke |
| 6 | RC-004/ST-001 | P0 | S4 recon repro test (from §A1 capture; **no entry/exit edits**) | build offline | **soak → Re-Arm** |
| 7 | RC-005/CR-002 | P0 | structured health schema (one strategy first) | build + unit offline | **agreement → Re-Arm** |
| 8 | F-002/ST-003 | P0 | NULL `pnl_usdt` audit + `risk_state_persistence_enabled` flip | code+test offline | restart-persist → Re-Arm |
| 9 | F-001 | P0 | portfolio_stats upsert/index/retention | code+test offline | bounded-growth → Re-Arm |
| 10 | F-003/BP-002 | P0 | atomic command claim + op_id idempotency | code+test offline | duplicate-consumer test |

### §A3 — Re-Arm Milestone (where all runtime-soak proofs land; exits the blackout)

Sequence (per rule 9 + LD-3 soak): rebuild images from pinned bases → reset PG to the post-RC-002 trustworthy schema (**MUST be a destructive volume wipe + fresh `initdb` replay of the current 38 init files — NOT `scripts/init-db.sh` re-apply over the existing volume**: the live ledger initialized 2026-05-26 still carries pre-`b0c414d` stale rows `36_live_trades_unique_open`/`37_aud009_…` and no row for `36_nui_commands_status_check`; `ON CONFLICT DO NOTHING` keys on filename and cannot reconcile renamed files, so a re-apply would re-run renamed migrations under new names and leave the old rows orphaned — a duplicated/untrustworthy ledger the disk-only drift gate can never catch. — RC-002 adversarial finding 2026-06-11) → reset demo account → **sequential, evidence-captured restarts** (respecting the `-1109` ~8-stream cap — see §E3) → per-strategy golden-parity + 1-day soak before each strategy is re-armed for trading. Update `CLAUDE.md` §6 + this document + tracker when blackout ends.

### §A4 — Milestone gate order (rule "fixed milestone order")

M0 Blackout+Capture → **M1 Make gates real** (RC-001, RC-002, F-004b, RC-003, RC-006) → **M2 Runtime safety & truth** (RC-004 build, RC-005, F-002, F-001, F-003) → **M3 DB pressure** (F-005, F-006) → **M4 Prove B.1 with artifacts** (B-001…B-005, B-003/E-004, B-004) → **M5 First deletion** (B-006 S6, delete-in-same-window) → **M6 Fleet migration + clean redeploy + Re-Arm** (B-007, BP-001, then BP-002 after F-003, BP-003/4 after B-006). No milestone starts until the prior is green WITH artifacts.

---

