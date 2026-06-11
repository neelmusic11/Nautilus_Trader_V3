# Plan 13 — Fresh-`initdb` Replay Fix + Clean DB Rebuild (Re-Arm prerequisite)

> **Status:** PHASE 1 DONE + GREEN (2026-06-11) — collation-robust bootstrap +
> 2 hardened gates landed; throwaway `initdb` replays clean (41-row ledger == 41
> files), 55 gates pass; 2×2 (2 delegated audits, ~18 findings) dispositioned in
> §8. **PHASES 2–4 (build-new + data-copy + swap) = operator-gated** (live
> downtime; hard-prereqs in §5: image-pin, pgbackrest stanza, carried-table diff).
> **Why this exists / PLAN DRIFT note:** surfaced 2026-06-11 by the Re-Arm
> *rehearsal* (non-destructive throwaway `initdb` replay). It is an **unplanned
> but mandatory detour** off the fixed milestone order (we were at M4→M5): the
> §A3 Re-Arm depends on a **destructive volume wipe + fresh `initdb`**, and that
> fresh `initdb` currently **FAILS** (CRITICAL). Re-Arm — and the platform's
> disaster-recovery path generally — is hard-blocked until this is fixed.
> **Return-to-track:** see §7 (after this lands, resume at M5/Re-Arm).
> Governed by `CLAUDE.md` §1 (2×2) / §5 (anti-drift) / §6. Status SoT: `00_INDEX.md`.

---

## 1. The bug (proven)

Fresh `initdb` over `postgres/init/*.sql` on an EMPTY DB aborts on the first file:

```
psql:/docker-entrypoint-initdb.d/00_cluster_config.sql:67: ERROR:
  relation "schema_migrations" does not exist
STATEMENT: INSERT INTO schema_migrations(filename, checksum)
           VALUES ('00_cluster_config.sql', '48e3...') ON CONFLICT DO NOTHING;
```

Mechanism (all verified): the ledger tail-`INSERT`s were retrofitted into **every**
init file (incl. `00_cluster_config.sql`), but the `schema_migrations` **table is
created by `00a_schema_migrations.sql`**. The postgres entrypoint globs init files
in **byte collation** (base image alpine/**musl** → byte order regardless of
`LANG`), and `_`(0x5F) < `a`(0x61), so **`00_cluster_config.sql` runs before
`00a_`** → INSERT before table → `ON_ERROR_STOP=1` aborts the whole init.

- Live DB is unaffected (it was `initdb`'d 2026-05-26 *before* the tail-INSERTs;
  fresh replay was never exercised under the container's collation).
- A prior handover (2026-05-29 finding #6) claimed this exact 42P01 was fixed —
  so this is a **regression** that no gate caught, because the drift gate checks
  each file's tail in isolation and **never checks replay ORDERING**.

## 2. Goals / non-goals

**Goals**
- G1 Fresh `initdb` from `postgres/init/` replays clean on an empty DB (musl AND glibc collation), producing a ledger whose row-count == init-file count.
- G2 A new acceptance gate that catches *ordering* regressions (actual replay, not static drift).
- G3 A clean, trustworthy DB for Re-Arm: correct schema + clean ledger, with the expensive market data carried over (no multi-hour re-backfill) and the trading-state / disk-bomb tables started empty.
- G4 Zero risk to the live platform until the new DB is built AND verified; trivial rollback.

**Non-goals**
- Re-opening live trading (that's the M5/M6 trading re-arm; gated separately on per-strategy golden-parity = M5 instrumentation).
- Touching strategy code, Alembic baseline semantics, or the FROZEN schema *content* (only the ledger-bootstrap ordering).

## 3. Fix approach (Phase 1) — chosen + rejected alternatives

**CHOSEN — A3 "collation-robust bootstrap":** add an idempotent
`CREATE TABLE IF NOT EXISTS schema_migrations(...)` (byte-identical column set to
`00a`) as the **first DDL** of the first-sorted file `00_cluster_config.sql`, with
a comment pointing to `00a_schema_migrations.sql` as the canonical/owning
definition. `00a` is unchanged (still creates `IF NOT EXISTS` + grants ref + its
tail). 
- Why robust: whichever of the two sorts first under the host's collation creates
  the table; the other's `IF NOT EXISTS` is a no-op. Works under **both** musl
  (00_cluster first) and glibc (00a first) — it does not *depend on* a collation
  assumption, it *removes* the dependency.
- Ripple: only `00_cluster_config.sql` body changes → re-run
  `scripts/sync_schema_migrations_checksums.sh` to refresh its tail checksum.
  **No rename → no rollback/count/glob ripple.**

**REJECTED — A1 "rename `00a`→ sort-first" (e.g. `000_schema_migrations.sql`):**
breaks the gate naming convention (`[0-9][0-9]_*` / `[0-9][0-9][a-z]_*` globs in
`test_h_schema_rollbacks.py`) → the file matches neither glob → orphan rollback +
count drift; also requires renaming the rollback file + editing its body + the
count-gate comment, and still only works under one assumed ordering. Higher
ripple, less robust. (Kept here so the audit can re-challenge.)

**Phase-1 file changes**
1. `postgres/init/00_cluster_config.sql` — prepend idempotent ledger `CREATE TABLE IF NOT EXISTS` (column set **byte-identical** to `00a`) + explanatory comment; re-sync tail checksum.
2. `postgres/init/00a_schema_migrations.sql` — fix the now-wrong comment ("Lexicographic ordering puts this file second … so the ledger exists before any other init file" → state the real musl-byte-order hazard + that `00_cluster_config.sql` bootstraps it defensively). Re-sync tail checksum (comment change alters body md5).
3. `postgres/rollback/00_cluster_config.rollback.sql` — add a one-line comment that `schema_migrations` is intentionally **not** dropped here (owned by `00a`), documenting the deliberate forward/rollback asymmetry (adversarial #1). No DDL change.
4. `tests/test_initdb_replay.py` (NEW) — the behavioral G2 gate (see §4).
5. `tests/test_initdb_bootstrap_invariants.py` (NEW) — static column-identity + first-file invariant (see §4).
6. Re-run `scripts/sync_schema_migrations_checksums.sh`; `test_schema_migrations_drift.py` + `test_sync_schema_migrations_stability.py` green.

## 4. New acceptance gate (Phase 1) — `tests/test_initdb_replay.py` (HARDENED per audit)

A *behavioral* gate (a static drift gate cannot catch ordering). There is **no
prior in-repo pattern** for a throwaway-boot test (all existing real-PG tests
`docker exec` the live container), so the lifecycle is specified explicitly here
— "mirror the convention" is insufficient (adversarial #3, edge F1).

**Anti-false-pass design (the gate must not lie — edge F1/F2, adversarial #3/#4):**
- **Empty PGDATA guaranteed:** `docker run` with **container-internal storage
  only** (NO `-v <hostdir>`), a **unique** container name
  (`nt-rearm-replay-<pid>-<rand>`), and `docker rm -f <name>` both **pre-flight**
  and in a `finally` (so a hard-killed CI run can't leave an orphan, and a stale
  same-named container can't be silently reused → carried-over ledger false-pass).
- **Positively assert init ACTUALLY ran** (not just "ready"): the official
  entrypoint logs "ready to accept connections" **twice** (temp init server, then
  real server) and on an `ON_ERROR_STOP` abort exits non-zero. So the gate keys on:
  (a) `docker wait`/inspect **exit code 0** for a one-shot run OR `pg_isready` on
  the **real** server after init; (b) container logs contain the init-running
  marker (`/docker-entrypoint-initdb.d/00_cluster_config.sql` executed); (c) every
  ledger row's `applied_ts` is within this run's wall-clock window (a carried
  ledger can't satisfy this).
- **Completion, not just count:** assert (a) **no `ERROR:`/`FATAL:`** lines in the
  init-phase logs — explicitly **allowing `NOTICE`/`WARNING`** (role-missing
  `RAISE NOTICE … skipped` at `00_cluster_config`/`02b` are normal on fresh
  replay, edge F3); (b) `count(*) == EXPECTED_COUNT` (import the constant from
  `test_init_file_count.py`, don't re-glob — adversarial #2); (c) **set-equality**
  `ledger.filenames == {disk *.sql basenames}` (the real protection).
- **Timeout-bounded;** on timeout dump `docker logs` into the assertion message.
- **Loud-skip ONLY if docker is genuinely unavailable** (never a silent pass;
  `feedback_skip_in_acceptance_gates_is_silent_failure.md`).

**Plus a static always-on companion (`tests/test_initdb_bootstrap_invariants.py`):**
- **Column-identity (adversarial #6):** extract both `CREATE TABLE … IF NOT EXISTS
  schema_migrations` blocks (`00_cluster_config.sql` + `00a_schema_migrations.sql`)
  and assert the column definitions are identical (whitespace-normalised) — under
  glibc `00a` wins, under musl `00_cluster` wins; `IF NOT EXISTS` makes the loser a
  no-op, so a column skew would be collation-dependent schema.
- **First-file invariant (adversarial #12):** assert the lexicographically-first
  `postgres/init/*.sql` under `LC_ALL=C` (= musl byte order) contains a
  `CREATE TABLE IF NOT EXISTS schema_migrations` — converts the implicit "the
  first file bootstraps the ledger" convention into an enforced invariant so this
  exact bug cannot silently regress again.

## 5. Rebuild + cut-over (Phases 2–4) — RUNBOOK (operator-gated; live downtime)

> Phases 2–4 take the platform PG down briefly and are **destructive to the OLD
> volume only at the very end**. They are NOT executed without an explicit
> operator go + a maintenance window. The build-new-then-swap shape (operator's
> proposal) is adopted because it keeps the live DB untouched until the new one
> is proven.

- **P2 Build fresh DB** on a NEW host dir (e.g. `./data/postgres_rearm`) from the
  **corrected** init files (Phase 1). Verify: replay gate green + ledger clean +
  schema diff vs live = only the intended ledger delta.
- **P3 Carry data** old→new via `pg_dump --data-only -t <table>` for the
  **expensive market data only**: `candles`, `candles_5m`, `funding_rates`,
  `market_caps` (and, if operator wants compliance history, `nui_audit_log` —
  but it is hash-chained + REVOKE ALL, so carrying it needs care). **Started
  EMPTY (NOT carried):** `schema_migrations`/seed tables (fresh init owns them),
  `portfolio_stats` (the 7.8M disk-bomb — F-001 reseeds upsert-latest),
  trading-state (`live_trades`, `position`, `order*`, `trade`, `account_event`)
  since Re-Arm resets the venue account anyway. **Exact carry/empty list is an
  operator decision (LD-RD-2 / §A3 account reset) — defaulted above, confirm.**
- **P4 Swap**: take a **filesystem-level** copy of the OLD bind dir as the rollback artifact (image-version-independent — NOT a pgbackrest backup, which would land under the OLD system-id; edge F12) → stop PG-dependent services in dependency order → repoint compose `volumes:` source `./data/postgres` → `./data/postgres_rearm` (prefer editing the compose source path over `mv`, less destructive; OLD dir keeps its name as rollback) → start PG → run post-swap boot gates (`test_pg_indexes_present` + alembic-head + table-existence — **NOT** a ledger-row-count equality; the live ledger legitimately won't equal file-count once data is carried/emptied, adversarial #13) → **`pgbackrest stanza-create` + immediate `pgbackrest backup --type=full`** (fresh `initdb` = new system identifier; existing backups are INVALID for the new cluster and there is ZERO PITR coverage until this runs — edge F8) → start services sequentially → **keep OLD dir as rollback**, delete only after a soak. **Rollback cut line:** clean rollback (stop, repoint to OLD, start) is only lossless BEFORE any service writes trading-state to the new volume; after that, rollback = restore-from-pre-swap-filesystem-copy and accept the loss (acceptable — Re-Arm resets the venue account anyway; edge F12).

**Phases 2–4 hard prerequisites (from audit — must be satisfied before operator-go):**
- **PIN THE IMAGE (edge F7, CRITICAL):** `postgres/Dockerfile` is `FROM postgres:16-alpine` + unpinned `pgbackrest` — directly contradicts the §6 "rebuild from PINNED bases" rule. Either pin `postgres:16.<minor>-alpine` + `pgbackrest=<ver>`, OR build the image ONCE and reuse the **same image digest** for the replay gate, the fresh build, and the swapped container. Record the digest in the runbook so rollback uses a known-good image.
- **HOST-DIR OWNERSHIP (edge F9, HIGH):** `setup-host-dirs.sh` only provisions `./data/postgres`. Before P2, create `./data/postgres_rearm` as **uid 70:70 mode 700** (build it via the container so ownership is correct by construction, or `chown -R 70:70`); honour the `pgdata` SUBDIR nesting; on SELinux/AppArmor hosts add the `:Z` label.
- **CARRIED-TABLE COLUMN DIFF (edge F10 / adversarial #11, HIGH):** before any `pg_dump --data-only`, run a column-level diff (`information_schema.columns` ordinal+type) live-vs-fresh for EACH carried table — a whole-DB diff is drowned by index/role noise. (Verified today: carried tables are defined only in `10_marketdata_schema.sql`, no ALTERs, the single Alembic migration `001_baseline` is a no-op — so parity holds *now*, but prove it per-build, don't assume.) Restore with `--disable-triggers` as superuser; post-load `count(*)` parity check; confirm no SERIAL/sequence on carried tables (or `setval`).
- **ALEMBIC HEAD (adversarial #14, MEDIUM):** verify live `alembic_version` == fresh `001_baseline`; if live ever advanced past baseline, `alembic upgrade head` the fresh DB before the schema diff.
- **`nui_audit_log` (edge F11 / adversarial #10, HIGH):** DEFAULT = start EMPTY (cleanest; archive the OLD dump as the compliance artifact). If carried: `ALTER TABLE … DISABLE TRIGGER aaa_compute_audit_hash`, COPY as superuser preserving original `row_hash`/`prev_hash`, re-validate the chain, re-enable — else the immutable log is silently re-hashed/forged on copy.

## 6. Acceptance / definition of done

- DoD-1 (Phase 1, offline+docker): `tests/test_initdb_replay.py` green; throwaway replay reaches "ready" with ledger count == file count; `test_schema_migrations_drift.py` + `test_init_file_count.py` + `test_h_schema_rollbacks.py` all green; the original rehearsal command now succeeds.
- DoD-2 (Phase 1): 2×2 clean (2 reviews + 2 delegated adversarial/edge audits; CRIT/HIGH block).
- DoD-3 (Phases 2–4): executed only on operator go; new DB verified before swap; OLD volume retained as rollback; documented in `00_INDEX.md`.

## 7. Return-to-track provision (anti-drift)

This plan is a **bounded detour**. On completion:
- The §A3 Re-Arm "fresh-initdb replay" step is unblocked → Re-Arm can proceed
  when the operator chooses (still gated, for *trading* re-arm, on M5 per-strategy
  golden-parity instrumentation).
- **Resume point:** `00_INDEX.md` dashboard → next milestone after M4 is **M5
  (B-006 S6 first deletion)**; Re-Arm (M6) lands the deferred M2/M3/M4 runtime
  soaks. This detour does NOT change milestone order; it removes a Re-Arm
  blocker. The tracker memory `project_redesign_execution_plan_2026_06_10.md`
  carries the explicit "back on track → M5/Re-Arm" pointer.

---

## 8. Audit disposition (2× delegated: adversarial + edge-case, 2026-06-11)

**Joint verdict:** the Phase-1 SQL fix *design* (A3 idempotent bootstrap) is correct and low-risk — both audits independently verified: `00_cluster_config.sql` is the byte-first init file, every one of the 41 files self-registers at its tail with its own basename, only `00a` creates the table, the checksum/sync/drift machinery tolerates the new CREATE-block (its lines don't match the tail regexes), `ALTER SYSTEM` ordering is a non-issue (psql autocommit, no BEGIN), and there is no secret/pgbackrest coupling in init. **The risk is entirely in the GATE's reliability** (it could false-pass) and in the **live rebuild/swap** (data-loss/DR). All blocking findings are resolved in §4 / §5 above.

| # | Sev | Finding | Resolution | Blocks |
|---|---|---|---|---|
| F1 | CRIT | Replay gate false-passes on non-empty PGDATA / carried ledger | §4: container-internal storage only, unique name, pre-flight+finally `rm -f`, assert init-ran marker + `applied_ts` within run window | P1 — DONE in spec |
| F2/#3 | HIGH | "ready to accept connections" double-log race; count alone insufficient | §4: key on exit-code 0 / real-server `pg_isready` + no `ERROR:` in init logs + set-equality | P1 — DONE in spec |
| #4 | HIGH | Orphan container leak on hard-kill | §4: unique name + try/finally `rm -f` + pre-flight cleanup | P1 — DONE in spec |
| F3 | MED | Log check false-fail on benign `RAISE NOTICE … skipped` | §4: key on `ERROR:`/`FATAL:` only, allow NOTICE/WARNING | P1 — DONE in spec |
| #6 | MED | Two CREATE blocks could skew columns (collation-dependent schema) | §4: static column-identity test in `test_initdb_bootstrap_invariants.py` | P1 — DONE in spec |
| #12 | MED | "first file bootstraps ledger" is an unenforced convention | §4: static `LC_ALL=C`-first-file-contains-CREATE invariant test | P1 — DONE in spec |
| #1 | MED | Forward/rollback asymmetry (rollback doesn't drop schema_migrations) | §3.3: annotate `00_cluster_config.rollback.sql` (intentional, 00a owns it) | P1 — DONE in spec |
| #2/F5 | LOW | Count gate fragile / count vs rollback gates aren't load-bearing here | §4: assert `EXPECTED_COUNT` + set-equality; DoD notes load-bearing = drift + replay | P1 — DONE in spec |
| #7 | LOW | `test_sync_schema_migrations_stability.py` missing from gate list | §3.6 + §6: added to DoD gate list | P1 — DONE in spec |
| F7 | CRIT | Image base not pinned (contradicts §6 pinned-bases) | §5 prereq: pin or reuse one digest across gate/build/swap | P2–4 |
| F8 | CRIT | Swap orphans pgbackrest stanza; existing backups invalid; no PITR | §5 P4: `stanza-create` + immediate full backup post-swap | P2–4 |
| F9 | HIGH | `./data/postgres_rearm` uid70/pgdata-subdir/SELinux | §5 prereq: provision 70:70 700, honour subdir, `:Z` | P2–4 |
| F10/#11 | HIGH | Carried-table column mismatch → silent COPY corruption | §5 prereq: per-table column diff + `--disable-triggers` + count parity | P2–4 |
| F11/#10 | HIGH | `nui_audit_log` hash-chain forged on data-only restore | §5 prereq: default EMPTY; if carried, disable trigger + revalidate | P2–4 |
| #14 | MED | Fresh DB stamped baseline may lag live schema | §5 prereq: verify alembic head live-vs-fresh | P2–4 |
| F12 | MED | Mid-swap rollback lossy; swap backup must be filesystem-level | §5 P4: rollback cut line + filesystem copy | P2–4 |
| #13 | LOW | Post-swap boot gate must NOT assert ledger-count equality on live | §5 P4: boot gates = indexes + alembic + table-existence only | P2–4 |
| #5/F6/F13 | — | Positive controls (fix design sound; init faithful to real) | recorded; no action | — |

**Brief-premise corrections (both auditors):** the "`position.quantity` text-column oddity" does **not** exist (qty is DOUBLE PRECISION) — drop it. The earlier-session note about a text `quantity` was on a *different* table/view; not relevant here.

## 9. Definition of Done — Phase 1 (refined)

Load-bearing gates (actually exercise the fix): `test_schema_migrations_drift.py`,
`test_sync_schema_migrations_stability.py`, the NEW `test_initdb_replay.py`
(behavioral) + `test_initdb_bootstrap_invariants.py` (static). Regression-guards
(unaffected by this change, kept green): `test_init_file_count.py`,
`test_h_schema_rollbacks.py`. **And** the original rehearsal command (§ REHEARSAL
finding doc) now reaches "ready to accept connections" with a clean 41-row ledger.
