# Re-Arm REHEARSAL finding — fresh `initdb` replay is BROKEN (CRITICAL, blocks Re-Arm)

> Found 2026-06-11 by a **non-destructive** Re-Arm rehearsal: replayed the current
> `postgres/init/*.sql` set onto a throwaway, fully-ephemeral Postgres container
> (same image `nt-v3-postgres:16-pgbr`, no live-data mount, `--rm`). The container
> **exited during init** — proving the §A3 destructive wipe + fresh-initdb would
> currently leave the platform DB unable to initialize. This is exactly what the
> rehearsal-before-wipe is for.

## Symptom
```
psql:/docker-entrypoint-initdb.d/00_cluster_config.sql:67: ERROR:
  relation "schema_migrations" does not exist
STATEMENT: INSERT INTO schema_migrations(filename, checksum)
           VALUES ('00_cluster_config.sql', '48e3...') ON CONFLICT DO NOTHING;
```
Container then exits non-zero → no DB.

## Root cause (confirmed)
1. `00_cluster_config.sql` ends with a ledger self-registration
   `INSERT INTO schema_migrations(...)` (line 67). These tail-INSERTs were
   **retrofitted** across all init files by the RC-002 / drift-gate work.
2. The `schema_migrations` **table is created by `00a_schema_migrations.sql`**.
3. The official postgres entrypoint runs init files in **shell-glob byte order**,
   and the base image is **alpine/musl** — musl collates in byte order regardless
   of `LANG` (`LANG=en_US.utf8` in the image, but `sort` still yields byte order).
   Byte order: `_` (0x5F) < `a` (0x61) ⇒ **`00_cluster_config.sql` runs BEFORE
   `00a_schema_migrations.sql`.** So the INSERT executes before its table exists.
   - Proof: `LC_ALL=C sort` ⇒ `00_cluster_config.sql` first; in-container `sort`
     ⇒ `00_cluster_config.sql` first; host `en_US.UTF-8 sort` ⇒ `00a` first
     (which is why nobody noticed by eyeballing `ls` on the host).
4. The entrypoint runs each file with `ON_ERROR_STOP=1` (confirmed in
   `/usr/local/bin/docker-entrypoint.sh`) ⇒ the first error aborts the whole init.

## Why the LIVE DB is fine (and this was never caught)
The live volume was `initdb`'d 2026-05-26, **before** the ledger tail-INSERTs were
retrofitted into `00_cluster_config.sql`. The live `00_cluster_config` ledger row
was added later by the sync/drift work against the already-existing table. A clean
fresh replay of the **current** disk state was never exercised — until this
rehearsal. (Note this also means the platform's disaster-recovery path — "lose the
PG volume, re-init from `postgres/init/`" — is currently broken independent of
Re-Arm. Latent CRITICAL.)

## Impact on Re-Arm
§A3 mandates **destructive volume wipe + fresh `initdb` replay** (precisely to
escape the live 37-row drifted ledger). With this bug, that wipe would destroy
the live DB and then **fail to rebuild it**. **Re-Arm MUST NOT proceed until the
init set replays cleanly on an empty DB.** The rehearsal is repeatable and is the
acceptance test for the fix.

## Fix shape (for the next work item, under the 8-step / 2×2 discipline — NOT yet done)
Ensure `schema_migrations` exists before ANY ledger tail-INSERT runs, in **byte
collation**. Options:
- Rename `00a_schema_migrations.sql` so it sorts before `00_cluster_config.sql`
  in byte order (e.g. `00_0_schema_migrations.sql`: `00_0` < `00_c`), OR move the
  `CREATE TABLE schema_migrations` to the very top of the first-sorting file.
- A rename touches the drift gate (`test_init_file_count.py` EXPECTED_COUNT,
  `test_schema_migrations_drift.py`), the file's own self-INSERT filename, and the
  live ledger expectation — apply the same migration-rename discipline used for
  `b0c414d` (36/37).
- **New acceptance gate to add:** a test that runs a throwaway `initdb` replay of
  the full init set and asserts it reaches "ready to accept connections" with a
  clean N-row ledger == disk file count. (A pure drift gate can't catch an
  *ordering* failure; only an actual replay can.)

## Rehearsal command (repeatable, non-destructive)
```
docker run -d --name rearm-rehearsal \
  -e POSTGRES_DB=nt_trading -e POSTGRES_USER=nt_trading_ops -e POSTGRES_PASSWORD=rehearsal \
  -e PGDATA=/var/lib/postgresql/data/pgdata \
  -v $PWD/postgres/init:/docker-entrypoint-initdb.d:ro \
  nt-v3-postgres:16-pgbr postgres -c wal_level=replica
# then: docker logs rearm-rehearsal  (look for the schema_migrations error / "ready")
# cleanup: docker rm -f rearm-rehearsal   (ephemeral, no live data touched)
```
