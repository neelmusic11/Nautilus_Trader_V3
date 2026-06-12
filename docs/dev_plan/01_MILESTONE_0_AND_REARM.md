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


---

## §A5 — RE-ARM STAGING MANIFEST (operator strategy: stage-before-Re-Arm)

**Strategy (2026-06-11):** accumulate as many changes as possible BEFORE Re-Arm —
code-complete + on branches, NOT live-applied — so the whole batch is checked +
verified together DURING the Re-Arm fleet rebuild + restart. Re-Arm becomes the
single验证 event for everything staged. Update this manifest as items land.

### Prereqs to Re-Arm (gating the §A3 sequence)
| # | Prereq | Status |
|---|---|---|
| P-1 | Fresh `initdb` replays clean (Plan 13) | ✅ DONE (branch `redesign-db-cleanup-plan13-14`) |
| P-2 | Manager image rebuildable + boots (dsn-import fix) | ✅ DONE (same branch) |
| P-3 | Pin image bases (Dockerfile `FROM …` + compose redis/proxy) by `@sha256` digest | ✅ DONE (same branch; 15 sites — see `14d_BASE_IMAGE_PINS.md`) |
| P-4 | `pgbackrest stanza-create` + full backup post-wipe in the runbook | ✅ DONE (runbook ready — see "P-4 RUNBOOK" below; F8/F12) |
| P-5 | Per-carried-table column diff before any data carry | ✅ DONE (`scripts/rearm-carried-table-column-diff.sh`; live==fresh for all 4 carried tables 2026-06-11; exit-1 drift path proven; F10) |
| P-6 | Fresh pre-wipe backup at Re-Arm time | ☐ (have `backups/pre_rearm_20260611_141600Z.dump`; re-take at Re-Arm) |

### Staged changes to VERIFY during Re-Arm (code-complete, not yet runtime-proven)
| Item | What lands at Re-Arm | Source |
|---|---|---|
| M2 RC-004/RC-005 | S4 recon-health + structured health soak | NS branches (◐) |
| M2 F-002 | `risk_state_persistence_enabled` flip + restart-persist | NS (◐) |
| M2 F-001 | portfolio_stats upsert → 7.8M→~8k row collapse (live) | NT-V3 (◐) |
| M2 F-003 | atomic command claim end-to-end NOTIFY soak | NT-V3/NS (◐) |
| M3 F-005/F-006 | query indexes + nightly retention (init 41/42 applied on fresh DB) | NT-V3 (◐) |
| M4 B-003/B-004 | gate-truth class cross-check + live v1/v2 parity run | NT-V3 (◐) |
| P-3 base pins | all images rebuild from `@sha256`-pinned bases (byte-identical) | ✅ branch (`14d`) |
| Plan 14 S2 | 8 dead tables stay dropped on the fresh DB (alembic `002`) | ✅ live + branch |
| **Plan 14 S3 additive** | unified `events` table + `log_event()` build clean on fresh initdb; NOTIFY contract preserved | ✅ branch (`5245fc8`; replay-proven) |
| **Plan 14 S3 cutover** | repoint 16 writers + 6 readers → `events`, backfill 5 tables, drop 11 sources + 3 triggers — **fleet-coupled, lands AT Re-Arm**; gates A2/B2/E1 (`14b §7h`) | 14b §7g (design done; cutover code TODO) |
| ~~Plan 14 S5~~ | ~~nautilus → `nautilus.*` schema~~ — **MOOTED by S6** (engine tables deleted; nothing to namespace) | superseded (14e/14f) |
| **Plan 14 S6** | DELETE the canonical projection: cdc-translator + ~30 engine tables + migration 33 + bridge canonical reconcile. **Eliminates the Re-Arm engine-table blocker** (no engine schema to recreate) | ✅ branch (14f) |
| Plan 14 S4 | 10 dead tables removed from the init build (capital ×2 + the S2-8 that else resurrect) — fresh initdb now 48 our-tables (was 57) | ✅ branch (replay-proven; live capital ×2 vanish at the wipe) |

### Re-Arm DB build (revised per Plan 14 S6 — engine tables deleted)

> **CORRECTION (2026-06-12, Plan 14 S6 audit).** The prior text claimed "the ~30
> nautilus tables are recreated by the engine on strategy boot." That was **FALSE**
> — the NT-core engine runs an in-memory cache and never writes PG; the engine
> tables were created by a one-time MANUAL `psql -f` loop and recreated by NOTHING,
> which was a latent Re-Arm blocker (fresh initdb would lack them → cdc-translator
> INSERTs fail). **S6 deletes the whole canonical projection**, so the blocker is
> gone: there is no engine schema to recreate at Re-Arm.

A fresh `initdb` produces only OUR tables (≈47 after S2+S4+S3+S6). So the Re-Arm DB
sequence is: wipe → fresh `initdb` (corrected, replays clean) → carry market data →
start platform (no cdc-translator) → **fleet restart applies the staged code** →
verify the whole staged batch. S3 write-path code rides this restart.

### P-4 RUNBOOK — pgbackrest re-stanza + first backup after the wipe (edge F8/F12)

**Why (F8, CRITICAL):** a fresh `initdb` mints a NEW PostgreSQL *system identifier*.
The existing pgbackrest stanza `nt-v3` in the repo (`./data/pgbackrest-repo`,
backups from 2026-05-31 — verified present) is bound to the OLD system-id, so after
the wipe: (a) those backups CANNOT restore the new cluster, and (b) `archive-push`
of the new cluster's WAL will FAIL on the system-id mismatch — i.e. **ZERO PITR
coverage** until the stanza is re-created and a fresh full backup is taken. The only
recovery in that window is the **pre-wipe filesystem copy of PGDATA** (F12 rollback
artifact — NOT a pgbackrest backup, which would land under the old system-id).

Facts (verified 2026-06-11): stanza `nt-v3`; pgbackrest runs IN `nt-v3-postgres` as
OS user `postgres` (peer auth, `pg1-user=postgres`, control DB `postgres`); config
mounted `./postgres/pgbackrest.conf:/etc/pgbackrest/pgbackrest.conf:ro`; repo host
`./data/pgbackrest-repo` → `/var/lib/pgbackrest`; backups invoked
`docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 …`.

**Step P4a — BEFORE the wipe (preserve the old repo as a safety net).**
The pre-wipe filesystem PGDATA copy is the primary rollback artifact (§A3 P4). Also
move the OLD pgbackrest repo aside intact so the old cluster stays restorable during
the rollback window AND the new cluster starts on a clean repo (avoids stanza-delete
footguns):
```bash
# fleet already down + PG stopped at this point in the §A3 sequence
mv ./data/pgbackrest-repo ./data/pgbackrest-repo.pre-rearm   # preserve old-system-id backups
mkdir -p ./data/pgbackrest-repo                              # fresh empty repo for the new cluster
# (host-dir owner/mode handled by scripts/setup-host-dirs.sh — repo dir is postgres-owned)
```
Rationale: starting on an EMPTY repo + `stanza-create` is cleaner and safer than
`stanza-delete --force` on the populated repo (no risk to the preserved old backups,
no stop/--force ordering hazard). `pgbackrest-repo.pre-rearm` is deleted only after
the post-Re-Arm soak, alongside the OLD PGDATA dir.

**Step P4b — AFTER fresh initdb + platform up + boot gates pass (new system-id live).**
Run in order; do not arm any strategy for trading until P4b completes:
```bash
PG=nt-v3-postgres
docker exec -u postgres $PG pgbackrest --stanza=nt-v3 stanza-create   # binds repo to NEW system-id
docker exec -u postgres $PG pgbackrest --stanza=nt-v3 check           # verifies archive_command + config round-trip
docker exec -u postgres $PG pgbackrest --stanza=nt-v3 backup --type=full   # FIRST PITR baseline of the new cluster
docker exec -u postgres $PG pgbackrest --stanza=nt-v3 info            # confirm: one full backup, new system-id, wal min==max fresh
```
**Acceptance:** `info` shows exactly one new full backup dated at Re-Arm time and a
WAL range that starts at the new cluster's first segment; `check` exits 0. Only then
is PITR coverage restored. (If the empty-repo approach is not used, the equivalent is
`stanza-delete --force` → `stanza-create` → `check` → `backup --type=full`, with PG
archiving stopped via `pgbackrest --stanza=nt-v3 stop` first; the move-aside path
above is preferred.)

**Where this sits in §A3:** insert P4b between "post-wipe boot gates pass" and
"sequential evidence-captured restarts" — backups must exist before any strategy
writes trading-state to the new volume.
