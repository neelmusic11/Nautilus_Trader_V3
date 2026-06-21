# L-8 — Operational Resilience adversarial audit

> Reviewer lens: "Can a single new operator with a normal workstation recover
> from any outage in <30 min using only the docs in `/home/neelesh/NT-V3/`?"
>
> Method: read every recovery doc end-to-end as if joining the team today;
> walk the operator path step by step; flag every place where the path
> breaks, where docs disagree with code, or where a critical recovery action
> has no documented procedure.

---

## 1. Executive summary

**Verdict: With caveats.**

A new operator following the docs CAN execute the most likely recovery
(Path A — container died, data intact) inside 30 min. Everything beyond
that is materially weakened by drift, missing artefacts, and several
operator-facing scripts that ship with wrong defaults. Specifically:

- The DR rehearsal runbook is high-quality and copy-pasteable, but the
  legacy `OPERATIONS.md §4 Path B/C` recovery path STILL references
  `data/postgres-wal/` and `archive_timeout=300` — both of which have been
  removed (`setup-host-dirs.sh:38-40` explicitly notes the WAL archive dir
  was retired). A new operator opening `OPERATIONS.md` first will execute a
  step that points at a non-existent directory.
- Two operator-facing scripts (`rotate_nui_password.sh`,
  `pg-backup.sh`) default to manager port **8096** while the manager
  actually listens on **8095** (`.env.example:12`,
  `docker-compose.yml:245`). A host-side run of either script (the path
  the docs specifically tell new operators to take) hits the wrong port
  and fails.
- The retention numbers documented for hourly backups (24) do NOT match
  what `pg-backup.sh:29` actually keeps (**6**). The doc-vs-code drift is
  in three places (`OPERATIONS.md §8`, `QUICKSTART.md §7`, `QUICKSTART.md
  §"disk filling"`).
- `MIGRATING_FROM_V2.md` does NOT exist anywhere in the tree, despite
  being in the audit plan and being the implied destination for V2
  operators (the cutover script `cutover-from-v2.sh` and the
  `decommission-v2.sh` script reference a migration story that has no
  written runbook).
- `00_cluster_config.sql` (INT-013A) has **no rollback** — it does
  `ALTER SYSTEM SET …` and `ALTER ROLE …` and creates `backup_user`, none
  of which are reversible without a corresponding `*.rollback.sql`.
- The `backup-freshness-check.sh` Telegram alert is a documented stub
  (`backup-freshness-check.sh:91-93`). A silent backup outage will only
  surface in `stderr` of the scheduler container — operators are not
  paged.

The bones of the recovery story are solid (pgBackRest is well-structured,
DR drill is rehearsable, Redis-loss rehearsal is well-thought-through),
but the operator-facing surface has accumulated meaningful drift since
3.1.0. The "30-minute new-operator" claim is true only for Path A; B/C
both break before the operator gets to a successful restore.

---

## 2. Critical findings

### C-1 — `pg-backup.sh` and `rotate_nui_password.sh` ship with wrong default port (8096 vs 8095)

**Files / lines:**
- `scripts/rotate_nui_password.sh:30` —
  `PORT="${NT_V3_MANAGER_PORT:-8096}"`
- `scripts/pg-backup.sh:51` —
  `NUI_PORT="${NUI_PORT:-8096}"`
- `.env.example:12` — `NT_V3_MANAGER_PORT=8095`
- `.env.example:15` — `NT_V3_DEV_PORT=8096`
- `docker-compose.yml:245` —
  `"${NT_V3_MANAGER_HOST_BIND:-127.0.0.1}:${NT_V3_MANAGER_PORT:-8095}:8095"`
- `postgres/scheduler/crontab:16,32-34` — `NUI_PORT=8095` (correct here)

**Operator pain (step-by-step):**

1. New operator follows `SESSION_AND_PASSWORD.md §3` and runs
   `scripts/rotate_nui_password.sh` from the host shell.
2. Script writes the new password to `secrets/nautilus_ui_password.secret`
   (line 62) and restarts the manager (line 69) — at this point the new
   password IS active.
3. Script then probes `http://127.0.0.1:8096/api/v1/token/login`
   (line 88-91). The manager is listening on 8095. The probe returns a
   connection refused / 000 / non-200 status.
4. Script exits 2 ("login probe returned HTTP $http_status — investigate"),
   leaving the operator with the impression that the rotation FAILED, when
   in fact the rotation SUCCEEDED but the verification probe targeted the
   wrong port. Operator may now delete or revert
   `secrets/nautilus_ui_password.secret`, breaking access entirely.

The same default-port bug exists in `pg-backup.sh:51`, where the
host-side invocation pattern documented in `OPERATIONS.md §8` ("Manual
on-demand backup") and `QUICKSTART.md §8` (`bash scripts/pg-backup.sh
hourly`) will fail with `ERROR: login failed HTTP 000` whenever the
operator runs it from the host (i.e., not via the scheduler container's
crontab, which overrides `NUI_PORT=8095` explicitly at line 32-34).

**Fix:** change both defaults to `8095`. The dev port `8096` belongs in
`.env.example:15` only, and the production code path should never default
to it.

---

### C-2 — Documented hourly retention is 24 dumps, code keeps 6

**Files / lines:**
- `scripts/pg-backup.sh:29` — `hourly)  KEEP=6  ;;`
- `docs/sys_docs/OPERATIONS.md:425-428` — table claims "hourly … keep
  newest 24"
- `docs/QUICKSTART.md:537-541` — same table, "hourly … keep newest 24"
- `docs/QUICKSTART.md:702-704` — "backups/ should stay under ~10 GB
  (24 × 450 MB hourly + 7 daily + 4 weekly)"

**Operator pain:**

A new operator counts the dumps in `backups/hourly/` and finds 6, not 24.
They reasonably assume the backup script is malfunctioning (a critical
incident path) and start debugging cron, the manager API, the scheduler
container — when in fact the script is doing exactly what it was coded to
do and the docs are wrong.

This bites hardest in disaster recovery: the docs imply a 24-hour PITR
window from rolling pg_dumps. In practice, the tier holds **6 hours** —
beyond that an operator must fall back to the daily tier (24 h granular)
or the pgBackRest archive. If the operator picked the strategy based on
the docs' claim, they will discover this gap mid-restore.

**Fix:** either make the code match the docs (`KEEP=24` for hourly) or
update three sites in the docs to say "newest 6". Either is a one-line
change; the inconsistency is the bug.

---

### C-3 — `OPERATIONS.md §4 Path B / C` references retired `data/postgres-wal/`

**Files / lines:**
- `docs/sys_docs/OPERATIONS.md:226` — `bash scripts/setup-host-dirs.sh   #
  re-creates with right perms (UID 70)`
- `docs/sys_docs/OPERATIONS.md:261` — "Archived WAL segments live at
  `./data/postgres-wal/`"
- `docs/sys_docs/OPERATIONS.md:268-271` — Prevention bullets reference
  `archive_timeout=300` and "WAL segment switch every 5 min"
- `scripts/setup-host-dirs.sh:38-40` — comment: "the WAL archive dir was
  retired — see `docs/sys_docs/STORAGE_TIERING.md`. WAL streaming is owned
  by pgBackRest on the host (Stage 3 of the tiering plan), not by an
  in-container archive_command."
- `scripts/pg-backup.sh:118-122` — "(Removed 2026-05-01) WAL archive
  housekeeping block deleted as part of WS-1 Stage 1c."

**Operator pain:**

1. New operator hits a corrupted PG data dir (Path B trigger).
2. Reads `OPERATIONS.md §4 Path B`, runs the documented
   `setup-host-dirs.sh` to recreate dirs with right perms.
3. Restores latest hourly dump per the doc.
4. Then reads §4 Path C ("point-in-time recovery") if a specific timestamp
   is needed. The PITR procedure says "Archived WAL segments live at
   `./data/postgres-wal/`" — that directory **does not exist** (Stage 1b
   `rmdir` removed it).
5. Operator now has a restored DB but no WAL archive to replay forward.
   They go looking for the WAL archive in the wrong place. Recovery time
   blows past the 30-minute target.

The correct path under the current architecture is to use pgBackRest:
`scripts/pgbackrest-restore.sh` (already exists) with `--target-time=…`.
But the OPERATIONS.md doc never mentions pgBackRest in the §4 PG recovery
runbook. The DR_DRILL_RUNBOOK and STORAGE_TIERING docs describe it well —
but only as a quarterly drill, not as the day-1 "PG is broken" runbook.

**Fix:** rewrite `OPERATIONS.md §4 Path C` around `pgbackrest-restore.sh
--type=time --target-time=…`. Drop §4 Path B's `setup-host-dirs.sh` step
or scope it explicitly to "if the dir was wiped". Remove Prevention
bullets §4.6.3-4.6.4 about `data/postgres-wal/` and `archive_timeout=300`
— these belong to the retired architecture.

Side note: `OPERATIONS.md §3 Resolution → curl
http://localhost:8095/api/v1/ping` then "Expected:
`{\"status\":\"ok\",\"version\":\"3.0.0\"}`" is wrong on version (current
is 3.1.17 per `QUICKSTART.md:3`). Cosmetic but undermines confidence in
this doc.

---

### C-4 — `MIGRATING_FROM_V2.md` does not exist

**Files / lines:**
- Audit plan lists `MIGRATING_FROM_V2.md` as in scope. Does not exist
  anywhere in the tree (`find /home/neelesh/NT-V3 -name
  'MIGRATING_FROM_V2*'` returns nothing).
- `scripts/cutover-from-v2.sh:4-12` — refers to a "checklist before
  touching V2" but no operator-readable runbook ties it to a procedure.
- `scripts/migrate-v2-data.sh` — exists.
- `scripts/decommission-v2.sh` — exists.

**Operator pain:**

A V2 operator looking to migrate has three scripts but no walk-through.
They must:

- read `cutover-from-v2.sh` to understand what it checks
- read `migrate-v2-data.sh` to understand how data ports
- read `decommission-v2.sh` to understand what gets shut down
- piece together the order from inline comments

A V2-to-V3 cutover is the highest-stakes operation in this codebase
(stops live trading on V2, brings up V3, copies data once and lets V2
go). It MUST have a doc.

**Fix:** author `docs/MIGRATING_FROM_V2.md` covering: pre-cutover gate
(`cutover-from-v2.sh` checklist), data-import (`migrate-v2-data.sh`),
overlay setup, V2 stop window, V3 take-over, decommission
(`decommission-v2.sh`), rollback if cutover fails (CRITICAL — this is
where operators most need a doc).

---

### C-5 — `00_cluster_config.sql` has no rollback

**Files / lines:**
- `postgres/init/00_cluster_config.sql` — does
  `ALTER SYSTEM SET idle_in_transaction_session_timeout = '5min'`,
  `ALTER SYSTEM SET log_lock_waits = on`,
  `ALTER SYSTEM SET deadlock_timeout = '1s'`,
  `ALTER SYSTEM SET log_min_duration_statement = '5000'`,
  `ALTER ROLE nt_trading_ops SET …`,
  `ALTER ROLE strategy_user SET …`,
  `CREATE ROLE backup_user IF NOT EXISTS`,
  `ALTER ROLE backup_user SET …`,
  `SELECT pg_reload_conf()`.
- `postgres/rollback/` — no `00_cluster_config.rollback.sql`.

**Operator pain:**

If INT-013A's tighter timeouts cause a regression in production (e.g., a
strategy startup query genuinely takes >120 s and gets killed), the
operator needs to roll the cluster config back. The `rollback/README.md`
documents "every NN forward migration has a corresponding NN rollback"
but the lowest-numbered file `00_cluster_config.sql` is exempt with no
recorded reason.

The correct rollback would be:

```sql
ALTER SYSTEM RESET idle_in_transaction_session_timeout;
ALTER SYSTEM RESET log_lock_waits;
ALTER SYSTEM RESET deadlock_timeout;
ALTER SYSTEM RESET log_min_duration_statement;
ALTER ROLE nt_trading_ops RESET statement_timeout;
ALTER ROLE nt_trading_ops RESET lock_timeout;
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'strategy_user') THEN
    EXECUTE 'ALTER ROLE strategy_user RESET statement_timeout';
    EXECUTE 'ALTER ROLE strategy_user RESET idle_in_transaction_session_timeout';
    EXECUTE 'ALTER ROLE strategy_user RESET lock_timeout';
  END IF;
END $$;
ALTER ROLE backup_user RESET statement_timeout;
ALTER ROLE backup_user RESET lock_timeout;
SELECT pg_reload_conf();
-- backup_user role itself: leave it; it's idempotently created and used
-- by the backup tier, dropping it would break the next backup run.
```

**Fix:** create `postgres/rollback/00_cluster_config.rollback.sql` with
the above content. Update `rollback/README.md` to acknowledge `00_*` is
included and is config-only (no DROP TABLE).

---

### C-6 — Backup script does not verify SHA-256 after write

**Files / lines:**
- `scripts/pg-backup.sh:79-105` — POSTs to
  `/api/v1/admin/pg/backup`, parses `path` and `size`, moves file into
  tier dir. **No `sha256sum` check after the move.**
- `docs/sys_docs/OPERATIONS.md §8` — does not mention SHA verification.
- `docs/sys_docs/STORAGE_TIERING.md §Layer 3` — cold-archive DOES verify
  SHA per partition (`csv_zst_sha256` in `cold_archive_log`). pg_dump
  tier does not.

**Operator pain:**

A truncated dump (caused by, e.g., the INT-013C 30-min wall clock killing
a long-running pg_dump on an unusually large `order_event` table) is
written to disk, the file is created with non-zero size, and the script
exits 0 ("ok: $SIZE bytes → …"). The operator has no signal that the
dump is corrupt until they actually try to `pg_restore` and the restore
fails mid-stream.

**Fix options:**

A. Manager-side: after `pg_dump` finishes, write a sibling
   `<filename>.sha256` file containing the dump's checksum. The host-side
   `pg-backup.sh` then verifies after `mv` and refuses to rotate if the
   sha doesn't match.

B. Host-side cheap version: after `mv`, run
   `sha256sum "$TIER_DIR/$TS_NAME" > "$TIER_DIR/$TS_NAME.sha256"`. Doesn't
   verify integrity (the hash is computed over a possibly-truncated
   file), but at least gives the restore-time operator something to
   compare against `pg_dump --list` output.

C. Run `pg_restore --list "$TIER_DIR/$TS_NAME" >/dev/null` after `mv`. If
   the file is truncated, `pg_restore` will error reading the table of
   contents. This is the cheapest meaningful sanity check and adds ~1-2s.

Option C is the smallest change for the most signal. Add it to
`pg-backup.sh:106` and gate the rotation step (108) on success.

---

### C-7 — Backup-freshness Telegram alerting is stubbed

**Files / lines:**
- `scripts/backup-freshness-check.sh:90-94`:

```bash
if [[ "${BACKUP_FRESHNESS_TELEGRAM:-0}" == "1" ]]; then
    # Stub — depends on telegram-relay's exposed alert endpoint contract.
    # When wired, this should curl-POST the alert message to the relay.
    echo "$(ts) [backup-freshness] WARN Telegram alert opt-in but relay endpoint stub not implemented" >&2
fi
```

**Operator pain:**

The whole point of backup-freshness-check is to defend against silent
backup-not-firing. The script correctly detects the failure (full > 14d
or diff > 2d), but the alerting path is a stub. The only output is to
stderr, which is captured by the scheduler container's `json-file` logs
— a place operators do not routinely look.

So the failure mode is: pgbackrest stops producing fulls (e.g.,
`backup-socket-proxy` is down), the freshness check correctly fires
every day at 04:00 UTC, the alert exits 1, the scheduler log captures it
— and nobody sees it for weeks until someone runs `docker logs
nt-v3-backup-scheduler | grep ALERT` by accident.

**Fix:** wire the Telegram path. Look at
`ops/telegram-relay/` for the existing send-message contract; either POST
to a relay endpoint or call `psql -c "SELECT pg_notify('nautilus_events',
'…')"` to trigger the relay's existing NOTIFY listener.

A 0-line interim fix: change `BACKUP_FRESHNESS_TELEGRAM:-0` to default
`1` AND replace the stub with `echo "$MSG" | mail -s "…" $OPERATOR` if
mail is available, so at minimum a configured operator gets paged.

---

### C-8 — Telegram-relay auth path is undocumented

**Files / lines:**
- `docker-compose.yml:534` —
  `DOCKER_HOST: "tcp://docker-socket-proxy:2375"` (telegram-relay reaches
  Docker via proxy)
- `docker-compose.yml:521-525` — telegram-relay reads
  `TELEGRAM_BOT_TOKEN_FILE`, `TELEGRAM_CHAT_ID_FILE`,
  `TRADING_OPS_DSN_FILE`
- `docs/sys_docs/OPERATIONS.md §11` — covers WHAT events fire but not
  HOW telegram-relay authenticates to anything (manager / PG / docker
  proxy).

**Operator pain:**

When a "STALE_DATA age_hours=999" alert fires (the canonical first sign
of relay misconfiguration per `OPERATIONS.md §11 Common alerting
issues`), the operator goes looking for the auth path. There is no doc
section that says "the relay reads the manager via X, the proxy via Y,
PG via Z." They must reverse-engineer it from `docker-compose.yml`
+ the relay's source.

`OPERATIONS.md §11 Common alerting issues` table mentions ONE specific
fix ("Verify compose has the env (3.1.0+ default)") but does not
generalize.

**Fix:** add a sub-section to `OPERATIONS.md §11` called "Authentication
paths" listing the three secrets the relay reads, the docker-proxy DNS
target, and the PG DSN-file path. Then a new operator can sanity-check
each one in turn.

---

### C-9 — JWT secret rotation guidance is partially wrong

**Files / lines:**
- `docs/sys_docs/OPERATIONS.md:388-392` — JWT rotation documented as
  `openssl rand -base64 48 > secrets/jwt_secret.secret`
- `docs/SESSION_AND_PASSWORD.md:140-144` — same procedure as
  `secrets/nautilus_ui_secret.secret` (the actually-correct file name)

**Operator pain:**

`OPERATIONS.md` says write to `secrets/jwt_secret.secret`. The
docker-compose mounts `secrets/nautilus_ui_secret.secret` (line 53). A
new operator following `OPERATIONS.md` writes to a non-mounted file, the
manager reads its existing secret on restart, NOTHING ROTATES, and the
operator now has two secret files on disk (`jwt_secret.secret` is
ignored, `nautilus_ui_secret.secret` is what's actually loaded) plus the
false belief that they've evicted all sessions.

The `SESSION_AND_PASSWORD.md` procedure is correct; `OPERATIONS.md §7` is
wrong.

**Fix:** edit `OPERATIONS.md §7` to use the correct file name
`secrets/nautilus_ui_secret.secret`, and add a cross-link to
`SESSION_AND_PASSWORD.md §5` as the canonical source.

While there: `OPERATIONS.md §7 Step 4` says "Test login" via direct
`POST /api/v1/token/login`. This works for the password, but does NOT
verify SSE/WebSocket existing sessions actually evict — the audit
question explicitly asks "does rotating JWT secret evict in-flight
WebSocket / SSE? Existing browser sessions? Telegram bot's API access?".
Answer per `SESSION_AND_PASSWORD.md §7` is YES for SSE (rotation drops
all open EventSource), but Telegram-relay does NOT use a JWT — it uses
`pg_dsn` + Telegram bot token, so JWT rotation does NOT impact the
relay's ability to keep functioning. Worth adding both clarifications
explicitly to `OPERATIONS.md §7`.

---

### C-10 — `start.sh` not in audit scope, but `bootstrap.sh` is referenced before it exists in some paths

**Files / lines:**
- `docs/QUICKSTART.md:21` — Step 2 is `./scripts/bootstrap.sh`
- `docs/QUICKSTART.md:38` — Step 3 is `./scripts/preflight.sh`
- `docs/QUICKSTART.md:53` — Step 4 is `./scripts/init-secrets.sh`
- `docs/QUICKSTART.md:373` — Step 5 is `bash scripts/setup-host-dirs.sh`
- `docs/QUICKSTART.md:391-396` — Step 6 RECOMMENDED path is
  `./scripts/install-from-release.sh`

**Operator pain (minor but real):**

QUICKSTART step 2 says "Linux: `./scripts/bootstrap.sh`" — but on a
truly fresh machine, the operator hasn't `git clone`'d yet (per Step 1)
inside a directory that has Docker installed. There's a circular
dependency in some VPS provisioning scenarios where Docker is only
present after bootstrap, but bootstrap is also what installs Docker. On
hosts where Docker is pre-installed, the operator can just go straight
to `init-secrets.sh`. This isn't broken, but step 2 should make the
"Docker pre-installed → skip" guidance louder.

`init-secrets.sh` is well-built: idempotent, prompts only for
non-existent secrets, generates DSNs from password, defaults `admin`
password (with start.sh nag). No findings.

`setup-host-dirs.sh` is well-built: idempotent, uses Docker for chown
(no host sudo), accommodates both UID 70 (postgres) and UID 1000
(scheduler). No findings.

---

## 3. Important findings

### I-1 — DR_DRILL_RUNBOOK is high-quality but assumes one PG database

**Files:** `docs/sys_docs/DR_DRILL_RUNBOOK.md`

The runbook is internally consistent, copy-pasteable, and a strong
artefact. Pass criteria are clear (§7). Verification helper exists
(`verify-dr-drill.sh`). But:

- §3 Phase 2's `docker run -d` line for the parallel PG container is
  ~30 lines long and does not robust-guard against `DR_DATA` being
  half-restored (e.g. pgbackrest-restore.sh exits non-zero mid-restore).
  The chain `&&` would catch this, but the operator paste-running the
  block won't see it as cleanly as if §3 had a small "abort on first
  error and clean up" wrapper.
- The runbook only validates ONE database (`nt_trading`). NT-V3's PG
  cluster has at least two logical DBs in scope (`nt_trading`,
  `nt_marketdata` per `init-secrets.sh:69-71`). DR drill never restores
  or checks `nt_marketdata`. If `nt_marketdata` is corrupt or stale, no
  one notices until a strategy starts and fails to load candles.
- Phase 4 translator replay only tests CDC replay against canonical NT
  tables; it does NOT verify `live_trades` is properly populated by the
  bridge actor on a restored DB. Bridge testing is implicitly out of
  scope (it's a per-strategy actor, not a service), but a doc note
  saying so would help.

**Fix:** add a Phase 3.5 section that runs the same `\dt` + count query
against `nt_marketdata` in the DR container, with pass criteria of
"newest candle row is < 24 h old". Or split the DR drill into two
side-by-side tracks (trading + marketdata).

---

### I-2 — Manager wall-clock kill of pg_dump leaves no documented cleanup

**Files:**
- `docs/sys_docs/DR_DRILL_RUNBOOK.md` — silent on this
- `scripts/pg-backup.sh:79-105` — assumes manager always returns the
  full path
- Audit-plan question 2: "what if a 30-min dump hits the wall-clock and
  gets killed? Does the truncated file exist? Is it cleaned up?"

**Reality:**

When the manager kills its `pg_dump` subprocess at 30 min, the partially
written file at `/backups/<filename>` (manager-container view, host-side
`./backups/<filename>`) is left on disk. The manager-side handler may or
may not clean it up. `pg-backup.sh:85-87` accepts whatever path the
manager returns — if the manager returns no path on failure, the script
exits 1 ("backup endpoint returned no path"). But if the manager returns
the path AND the file is truncated, the script will happily `mv` the
truncated file into `backups/hourly/` and rotate.

This is the same root cause as **C-6**. Recommended fix: the
`pg_restore --list "$TIER_DIR/$TS_NAME"` smoke test on every move.

---

### I-3 — `setup-host-dirs.sh` documents an ops step that QUICKSTART misses

**Files:**
- `scripts/setup-host-dirs.sh:78-84` — final echo prompts:
  ```
  WS-1 Stage 4 v3 operator step (audit-2 F-AUDIT2-4 / Item 10):
    Create the PG password file consumed by cold-archive.sh:
      install -m 0600 /dev/null secrets/.pgpass.cold-archive
      echo 'nt-v3-postgres:5432:nt_trading:nt_trading_ops:<PASSWORD>' \
           > secrets/.pgpass.cold-archive
  ```
- `docs/QUICKSTART.md` — Steps 5-6 do not mention this.

**Operator pain:**

A new operator runs `setup-host-dirs.sh`, sees the trailing prompt, may
or may not act on it. If they don't, the cold-archive runs at 02:00 UTC
and exits with rc=11 ("PGPASSFILE missing or wrong mode" per
`cold-archive.sh:26`). The operator wakes up to a backup-not-firing
incident on day 2.

**Fix:** add an explicit Step 5b in QUICKSTART.md (between
setup-host-dirs.sh and start.sh) that creates this file. Or have
`setup-host-dirs.sh` create it as a 0-byte 0600 file so the script
fails-fast with "fill this in" instead of silently working until 02:00.

---

### I-4 — Cron entries documented as host-installed vs scheduler-managed

**Files:**
- `docs/QUICKSTART.md:528-542` — Step 7 says
  `bash scripts/install-backup-cron.sh` registers HOST cron entries
- `docs/sys_docs/STORAGE_TIERING.md:704-708` — declares "All host crontab
  entries for NT-V3" are removed and replaced by the scheduler container
- `postgres/scheduler/crontab` — IS the in-container crontab
- `scripts/install-backup-cron.sh` — STILL exists and STILL touches the
  host crontab

**Operator pain:**

QUICKSTART tells the new operator to install host cron entries. But
STORAGE_TIERING says the host has zero NT-V3 crontab and the scheduler
container owns everything. A new operator who follows QUICKSTART literally
ends up with TWO competing schedulers: the host's `crontab -l` calling
`pg-backup.sh hourly` (which fails on port 8096 — see C-1) AND the
scheduler container's `pg-backup-hourly` cron entry (which works).

This was clearly an architecture migration in flight (host cron → scheduler
container). The migration completed in the scheduler design but
QUICKSTART step 7 was not updated.

**Fix:** delete or rewrite QUICKSTART step 7. The scheduler container
auto-runs from compose; no host cron should be needed. If `install-
backup-cron.sh` still has any role, it must be clearly scoped to "if you
choose not to run the scheduler container".

---

### I-5 — `OPERATIONS.md §8` "off-site backup" is described as Tier B (deferred)

**Files / lines:**
- `docs/sys_docs/OPERATIONS.md:480-491` — "Tier B (off-site backup,
  trade-shadow JSON, warm-standby replica) and Tier C (filesystem
  snapshots, off-site PG replica, pgBackRest) are designed but not yet
  built — see CUTOVER_PORT_LOG.md 'Durability layer' for the design notes."

**Operator pain:**

The document describes pgBackRest as a deferred Tier C while WS-1
Stage 3 has actually shipped pgBackRest into the in-flight architecture
(see `BUILD_PROCESS.md:71`, "WS-1 Stage 1 done at a2eceba"). The status
tags in OPERATIONS.md have not kept up with reality.

**Fix:** rewrite the "Off-site backup" section. pgBackRest is now Tier 2
shipped (per STORAGE_TIERING.md). Tier B (off-site / S3) is the actual
deferred tier; rclone-to-S3 is correct guidance for it.

---

### I-6 — Container restart impact on in-flight pg_dump is undocumented

**Audit question 5:** "In-flight pg_dump: process is killed mid-stream
→ corrupt partial file. Is it cleaned up?"

**Findings:**
- The manager's `_backup_conn.close()` in finally — referenced in audit
  question, presumed to release the advisory lock. Not verified in
  this audit (out of scope — backend code lens), but the lock theory is
  sound.
- The truncated file IS created and moved by `pg-backup.sh` (see C-6
  / I-2). On manager restart, the next `0 * * * *` cron tick will run
  another backup, the new full dump will appear, and the corrupt file
  is rotated out within 6 cycles (the new KEEP=6 — see C-2).
- No doc anywhere covers this. A new operator restarting the manager
  during an active backup window has no idea what to expect.

**Fix:** add to `OPERATIONS.md §3 Manager Restart`:

> **In-flight backup window**: if `pg-backup.sh` is mid-run when
> `docker compose restart manager` is issued, the dump is truncated.
> The file is rotated out automatically over the next 6 hourly runs.
> If you need a verified-clean backup right after a restart, run
> `bash scripts/pg-backup.sh hourly` manually.

---

### I-7 — Strategy SDK direct PG writes audit (`nui_audit_log`)

**Audit question 6:** "do strategy actors write directly to PG (yes, per
`nui/sdk/client.py`) — so audit goes through PG, not the manager. OK."

**Findings:**

I did not deep-dive `nui/sdk/client.py` (out of scope for the L-8 lens,
which is operator-facing). The claim that audit writes go through PG and
not via the manager is consistent with the architecture: bridge actor
writes `live_trades`, audit_log INSERT triggers fire `pg_notify
nautilus_events`, telegram-relay listens to that channel. So a manager
restart does not cause audit-log loss.

This claim is documented obliquely in `OPERATIONS.md §11` ("Event types
broadcast" table). Could be made explicit in §3 Manager Restart's
"side-effects" list.

---

### I-8 — `verify-dr-drill.sh` is good but cleanup-on-failure is implicit

**Files:** `scripts/verify-dr-drill.sh:1-119`

The script is well-structured: argparse-style flags, color-coded
chk/fail, reads `live_trades` parity, verifies translator-replay
`failed=0`, exits non-zero on any FAIL. Two improvements:

- If a FAIL happens, the DR container is left running. A new operator
  expects "the script did its thing, I can move on" — but the next
  drill will find port 5434 taken and abort. Docs (`DR_DRILL_RUNBOOK
  §6`) do cover cleanup explicitly, but the script could call into the
  cleanup commands on FAIL with a `--keep-on-failure` opt-out. (Or
  document the assumption louder.)
- The script accepts `--dr-port` for back-compat ("no-op") but the
  runbook explicitly says it was removed. New operators reading
  `--help` see the flag and get confused.

These are minor; the script does its core job correctly.

---

## 4. Minor findings

### M-1 — `OPERATIONS.md §3` says version `3.0.0` (current is 3.1.17)

`OPERATIONS.md:151-152`:
```
sleep 5 && curl -s http://localhost:8095/api/v1/ping
# Expected: {"status":"ok","version":"3.0.0"}
```

`QUICKSTART.md:3` says current version is `[3.1.17]`. Cosmetic.

### M-2 — README of `_archive/` is mentioned but I did not verify gitignore status

The audit question 10 says "the 4 living docs (INTEGRATION_CHECKLIST,
NUI_INTEGRATION_MAP, OPEN_QUESTIONS, SESSION_STATE) — are they still
gitignored?" `find` shows `INTEGRATION_CHECKLIST.md`, `OPEN_QUESTIONS.md`,
`SESSION_STATE.md` in `_archive/`. `NUI_INTEGRATION_MAP.md` is in
`docs/sys_docs/` (not archived). Verify reality matches the
`_archive/README.md` claim. Did not deep-check `.gitignore` against the
in-tree paths in this audit pass.

### M-3 — `pg-backup.sh` documented as "Tier-A item A3" but architecture has moved to STORAGE_TIERING

`pg-backup.sh:2` — comment says "Tier-A item A3 in CUTOVER_PORT_LOG.md"
but CUTOVER_PORT_LOG is in `_archive/`. The script's job is now
"hourly/daily/weekly pg_dump tier as a complement to pgBackRest" per
STORAGE_TIERING. Doc-comment drift, no operational impact.

### M-4 — `pgbackrest-restore.sh` referenced from DR_DRILL but not from OPERATIONS

The DR drill uses `scripts/pgbackrest-restore.sh`; OPERATIONS §4 (PG
recovery) does not. New operators reading OPERATIONS first will not
know this script exists.

### M-5 — `verify-redis-loss.sh` has the same `--phase pre/post` shape as `verify-dr-drill.sh` but the docs treat them differently

REDIS_LOSS_REHEARSAL.md §9 documents `verify-redis-loss.sh --phase pre`
/ `--phase post`. DR_DRILL_RUNBOOK.md §8 documents `verify-dr-drill.sh
--dr-name … [--skip-translator-replay]`. The two helpers serve parallel
purposes (drill verification) but have entirely different CLIs. Minor
inconsistency that confuses operators switching between them.

### M-6 — `init-secrets.sh` mode comment says `0700` but writes via `chmod 700`

`init-secrets.sh:14-15`:
```bash
mkdir -p secrets
chmod 700 secrets
```
…and individual files via `chmod 600 "$file"` (line 25). All correct.
The audit-plan claim that the script asks "13 questions" is consistent
with QUICKSTART's table. No finding here, just verification done.

### M-7 — `redis` container does NOT define a `mem_limit` separately from `cpus`

`docker-compose.yml:128-132`:
```yaml
deploy:
  resources:
    limits:
      cpus: "1.0"
      memory: 1280M
```

Redis is configured `--maxmemory 1gb` (line 117) and Docker limit is
1280M. If Redis hits its `noeviction` ceiling at 1GB, the container has
~280MB of headroom for stack + page cache before OOM-kill. That's tight
but OK. Doc-wise, REDIS_LOSS_REHEARSAL.md §10 says "Redis OOM scenarios
— separate rehearsal if needed." Recommend documenting this 280MB
headroom delta in CDC_TRANSLATOR_RUNBOOK §1 so an OOM-investigating
operator knows the host-Redis-process boundary.

---

## 5. Cleared concerns

These I worried about but found documented or coded properly:

- **Migration rollbacks 01-34** — every `postgres/init/NN_*.sql` from 01
  onwards has a corresponding `postgres/rollback/NN_*.rollback.sql`.
  Lexicographic listing matches one-to-one. Only `00_cluster_config.sql`
  is missing (see C-5).
- **Login rate limit clearing on rotation** — `rotate_nui_password.sh`
  bounces the manager and that's documented as the rate-limit-clearing
  side effect (line 13-14 of script docstring,
  `SESSION_AND_PASSWORD.md §6`).
- **Rotation does not log the new password** — verified in
  `rotate_nui_password.sh`; password value never echoed (except in
  `--random` mode where it's printed once with a clear "save this"
  warning, lines 80-82, 102-105).
- **Restart on schema changes** — well-documented through the
  `restart: unless-stopped` Docker policy + `depends_on` healthchecks
  in `docker-compose.yml:240` (manager waits for postgres healthy).
- **Backup advisory lock** — `pg-backup.sh` invokes the manager's
  `/admin/pg/backup` endpoint which, per audit-plan note INT-013C, holds
  an advisory lock + 30-min wall clock. Architecturally sound.
- **DR drill runbook safety guardrails** — DR_DRILL_RUNBOOK.md:11
  explicitly forbids `DROP DATABASE` on live PG; Phase 5 cleanup uses
  alpine container for permission-clean rm; both good.
- **Bridge↔canonical reconciliation post-Redis-loss** — Phase 6 of
  REDIS_LOSS_REHEARSAL.md (lines 215-237) explicitly tests this with a
  zero-row query. Strong artefact.
- **`stablecoin canary` alert + filter coverage** — three filter sites
  named explicitly in CDC_TRANSLATOR_RUNBOOK.md:240-244. Operator
  knows where to fix on a regression.
- **`emergency-restart.sh` exists** (per `find`) — useful safety hatch,
  not formally required by docs but available.
- **`watchdog.sh` exists** — referenced in CDC_TRANSLATOR_RUNBOOK
  obliquely; provides a recovery floor for stuck containers. Not in
  scope for this lens, but its existence is reassuring.
- **`init-secrets.sh` interactivity** — the script is well-built:
  prompts only for non-existent secrets, generates DSNs from password,
  defaults `admin` password (with start.sh nag for change). Idempotent.
- **`setup-host-dirs.sh` UID alignment** — both UID 70 (postgres) and
  UID 1000 (scheduler/cold-archive) handled correctly. Idempotent.

---

## 6. Where the operator path actually breaks (step-by-step trace)

To reinforce the 30-min recovery claim:

### Scenario A — PG container died, data intact

**Actual operator path that works:**

1. `docker ps -a | grep postgres` shows Exited
2. `docker compose start postgres` → up in ~30 s
3. `docker compose restart manager` → manager re-LISTENs
4. Done. Recovery <2 min.

**Doc accuracy:** OPERATIONS.md §4 Path A is correct end-to-end.

### Scenario B — PG data dir corrupted

**Doc-driven path (broken):**

1. `docker compose down`
2. `sudo rm -rf data/postgres/*` ← OK
3. `bash scripts/setup-host-dirs.sh` ← OK
4. `docker compose up -d postgres` ← OK
5. `LATEST=$(ls -1t backups/hourly/*.dump | head -1)` ← gets a file
   from the now-6-deep tier (operator may believe it has 24 hours of
   coverage per docs)
6. `docker exec -i nt-v3-postgres pg_restore -U nt_trading_ops -d
   nt_trading --clean --if-exists < "$LATEST"` ← runs

If the dump from step 5 is intact, this works. If it's the truncated
dump described in C-6 / I-2, `pg_restore` errors mid-stream. Operator
must fall back to the daily tier and accept >24h data loss. Combined
RPO under doc claim: claimed 1h, actual up to 24h (worst case after the
6-deep hourly tier rotation purges the last good one).

**Path C — point-in-time recovery (broken per C-3):**

Doc-driven path points at `data/postgres-wal/` which doesn't exist.
Operator stuck. The correct path is `scripts/pgbackrest-restore.sh
--type=time --target-time=…` but no operations doc currently mentions
it.

### Scenario C — Manager won't start after JWT secret rotation

**Doc-driven path (broken per C-9):**

1. Operator follows OPERATIONS.md §7
2. `openssl rand -base64 48 > secrets/jwt_secret.secret` ← writes WRONG
   file
3. `docker compose restart manager` ← manager loads
   `secrets/nautilus_ui_secret.secret` (the real one) which is unchanged
4. "Verify new secret is loaded" by `curl /api/v1/ping` → returns ok
5. Operator believes rotation is done. Sessions are NOT evicted. False
   sense of security.

If they instead followed `SESSION_AND_PASSWORD.md §5`, they would write
to the correct file `secrets/nautilus_ui_secret.secret` and the rotation
would work.

### Scenario D — V2 → V3 cutover

**No doc.** Operator must reverse-engineer from three scripts. Risk-
weighted, this is the worst gap; if a V2 cutover goes wrong mid-way,
there's no documented rollback path back to a clean V2 state. C-4
covers this.

---

## 7. Recommended fix priority

Priority "blocks new-operator 30-min recovery":

1. **C-1** (port 8096 default) — 2-line fix, immediate operator pain
   for anyone running `pg-backup.sh` or `rotate_nui_password.sh`
   manually.
2. **C-3** (OPERATIONS.md §4 Path B/C is wrong) — full rewrite of the PG
   recovery section around pgBackRest. Without this, Path C is broken
   for every new operator.
3. **C-2** (24 vs 6 retention) — one-line code or three-place doc fix.
   Material to disaster RPO claim.
4. **C-4** (MIGRATING_FROM_V2.md missing) — V2 operators are stranded
   without a written runbook for the highest-stakes operation.

Priority "blocks day-2 operations":

5. **C-9** (JWT rotation file name wrong in OPERATIONS.md) — operators
   will silently fail to rotate.
6. **C-7** (backup-freshness Telegram stub) — silent backup outages will
   not alert.
7. **C-6 / I-2** (pg_dump no SHA verify) — cheap fix
   (`pg_restore --list` smoke test) closes the truncation hole.

Priority "polish + clarity":

8. **C-5** (00_cluster_config rollback) — write the file.
9. **I-3** (cold-archive PGPASSFILE) — QUICKSTART should reflect the
   setup-host-dirs.sh nag.
10. **I-4** (host cron vs scheduler container conflict) — rewrite
    QUICKSTART step 7.
11. **I-5** (OPERATIONS.md Tier B/C status) — update to reflect
    pgBackRest already shipped.
12. **C-8** (telegram-relay auth path docs) — small section addition.
13. Minor findings M-1..M-7 — single-line edits.

---

## 8. Summary table

| Finding | Severity | File | Operator pain |
|---|---|---|---|
| C-1 | Critical | `rotate_nui_password.sh:30`, `pg-backup.sh:51` | Wrong default port; rotation false-fails |
| C-2 | Critical | `pg-backup.sh:29` vs `OPERATIONS.md §8` | RPO claim wrong by 4× |
| C-3 | Critical | `OPERATIONS.md §4 B/C` vs `setup-host-dirs.sh:38-40` | PITR runbook points at retired dir |
| C-4 | Critical | `MIGRATING_FROM_V2.md` (missing) | V2 cutover has no runbook |
| C-5 | Critical | `postgres/rollback/00_cluster_config.rollback.sql` (missing) | INT-013A non-rollback-able |
| C-6 | Critical | `pg-backup.sh:79-105` | Silent truncated dumps |
| C-7 | Critical | `backup-freshness-check.sh:90-94` | No paging on silent backup loss |
| C-8 | Critical | `OPERATIONS.md §11` | Telegram-relay auth path undocumented |
| C-9 | Critical | `OPERATIONS.md §7` vs `SESSION_AND_PASSWORD.md §5` | Wrong file name; rotation no-ops |
| C-10 | Critical-soft | `QUICKSTART.md` step 2 | Bootstrap circular dep on pre-installed Docker |
| I-1 | Important | `DR_DRILL_RUNBOOK.md` | DR drill skips `nt_marketdata` |
| I-2 | Important | (cleanup of mid-stream killed pg_dump) | Truncated file rotated in |
| I-3 | Important | `setup-host-dirs.sh:78-84` | PGPASSFILE side-effect on day-2 |
| I-4 | Important | `QUICKSTART.md §7` vs scheduler crontab | Two competing schedulers possible |
| I-5 | Important | `OPERATIONS.md §8` Tier-B status | Wrong "deferred" claim for pgBackRest |
| I-6 | Important | `OPERATIONS.md §3` | No restart-during-backup section |
| I-7 | Important (cleared) | `OPERATIONS.md §11` | Audit-log path is correct, could be louder |
| I-8 | Important | `verify-dr-drill.sh:34-43` | Stale `--dr-port` flag |
| M-1 | Minor | `OPERATIONS.md:151` | Wrong version string |
| M-2 | Minor | `_archive/` 4-living-docs | Verification deferred |
| M-3 | Minor | `pg-backup.sh:2` | Stale CUTOVER_PORT_LOG ref |
| M-4 | Minor | `OPERATIONS.md §4` | pgbackrest-restore.sh not cross-linked |
| M-5 | Minor | `verify-{redis-loss,dr-drill}.sh` | CLI mismatch |
| M-6 | Minor | `init-secrets.sh:14-15` | None — verified correct |
| M-7 | Minor | `docker-compose.yml:128-132` | 280MB redis headroom undocumented |

---

## 9. Final operator verdict

A NEW operator joining today, opening `QUICKSTART.md` and walking it
end-to-end on a fresh host, will:

- successfully bring the stack up (~85% of the path is correct)
- successfully recover from Path A (container died) in <5 min
- fail or time out on Path B (data corruption) due to truncated-dump
  risk (C-6) and 6-hour-not-24 retention (C-2)
- fail on Path C (point-in-time recovery) immediately because of C-3
- fail their first JWT rotation due to C-9
- silently miss a backup-not-firing incident due to C-7
- fail their first manual run of `pg-backup.sh` or
  `rotate_nui_password.sh` from the host due to C-1

The 30-minute SLA is achievable for the most-common scenario only.
Anything more nuanced is gated by 4-6 critical findings, all of which
are 1-line code or doc fixes.

The good news: the recovery infrastructure (pgBackRest, scheduler
container, DR drill rehearsal, Redis-loss rehearsal, the cold-archive
audit table) is well-built and the rehearsal scripts work as advertised.
The gap is the operator-facing documentation layer that points at the
infrastructure incorrectly.

End of L-8 audit.
