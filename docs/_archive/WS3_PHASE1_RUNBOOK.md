> **⚠️ ARCHIVED — frozen historical record. Do not act on this document.**
> Current canonical sources: [`docs/sys_docs/ARCHITECTURE.md`](../ARCHITECTURE.md) +
> [`CHANGELOG.md`](../../CHANGELOG.md). See
> [`docs/_archive/README.md`](README.md) for the archive index.

# WS-3 Phase 1 Runbook — Enable NT-core CachePostgresAdapter on `ns4dca-ctl` canary

> **🛑 SUPERSEDED 2026-05-02 — DO NOT FOLLOW THIS RUNBOOK.**
>
> **Active plan**: [`WS3_OPTION_E_PLAN.md`](WS3_OPTION_E_PLAN.md) — fleet rollout SHIPPED 2026-05-03 (`[3.1.14]`). All 4 strategies on Redis MsgBus + CDC translator. Phases 6-7 (cache=redis, bridge retirement) formally CANCELLED. See `WS3_OPTION_E_PLAN.md` §0 for the final-state decision log.
>
> **Operational runbook for the shipped system**: [`CDC_TRANSLATOR_RUNBOOK.md`](CDC_TRANSLATOR_RUNBOOK.md) — translator lag, Redis crash, stablecoin breach, replay procedures.
>
> **Why this runbook is preserved (not deleted)**: forensic record of the 2026-05-02 Patch 05 boot-smoke attempt that uncovered the `CachePostgresAdapter` partial-implementation gap. Useful only as historical context if the cache=postgres approach is ever revisited (no current plan to do so).
>
> This runbook documented the original plan to enable NT-core's `CachePostgresAdapter`
> as the cache backing on the canary strategy. The 2026-05-02 boot smoke against
> `nt-v3-ns4dca-ctl` (Patch 05 applied) uncovered that pristine NT-core v1.224.0
> ships `CachePostgresAdapter` as a **partial implementation**: only 15 of 41
> abstract methods on `CacheDatabaseFacade` are overridden. The boot path crashed
> on the first plural-load (`load_instruments`), and a forensic audit found
> upstream v1.225.0 and v1.226.0 ship a byte-identical adapter — the gap is
> not closing on upstream's roadmap visible to us.
>
> The active plan **pivots to Option E**: use NT-core's officially-supported,
> kernel-wired Redis MessageBus (`type: redis`) as a publish channel, plus a
> small out-of-process **CDC translator service** that consumes from the Redis
> stream and projects events into the canonical PG schema we already applied.
> Zero NT-core patches (Patch 05 is reverted), bridge stays running as a safety
> net, no hot-path Rust changes.
>
> **Read [`WS3_OPTION_E_PLAN.md`](WS3_OPTION_E_PLAN.md) for the current
> architecture, phased rollout, schema mapping, and acceptance criteria.**
>
> The content below is preserved as historical record of the Patch 05 attempt
> and the audit chain that produced the pivot. Do not execute anything from
> this runbook against production.

---

_Original status (2026-05-02, pre-pivot): DRAFT — produced from adversarial audit of WS-3 Phase 1 readiness (audit-1 findings F-WS3-A1..F-WS3-F4). Not yet executed._

This runbook captures every decision, prerequisite, command, and rollback step for enabling NT-core's `CachePostgresAdapter` (the canonical PG persistence layer) on the `ns4dca-ctl` canary strategy. Phase 1 is the first of six WS-3 phases; the others (Phase 2 = expand to other 3 strategies, Phase 3 = backfill, Phase 4 = cut bridge reads to NT-core tables, Phase 5 = retire WS-2 projection, Phase 6 = drop `live_trades`) are out of scope here.

---

## Critical fact corrections (audit-1 → spec drift fix)

The HANDOVER doc + earlier audit text repeatedly referred to "`nautilus_orders` / `_trades` / `_positions` / `_accounts` / `_instruments`" tables. **Those names are wrong.** NT-core's actual schema (`nautilus_core/schema/sql/tables.sql` v1.224.0) creates tables with **singular, non-prefixed** names:

| NT-core table | NT-V3 collision? | Notes |
|---|---|---|
| `account` | none | NEW — small reference table |
| `"order"` | none | RESERVED WORD; quoted in NT-core SQL |
| `order_event` | none — note `order_events` (plural) is a different NT-V3 audit table | NEW |
| `"position"` | none | RESERVED WORD; quoted in NT-core SQL |
| `trade` | none | NEW |
| `instrument` | note `instruments` (plural) is a different NT-V3 cached-instrument table | NEW |
| `account_event` | none | NEW |
| `currency`, `strategy`, `client`, `trader`, `general`, `chain` | none | small reference rows |
| `bar`, `quote`, `signal`, `custom` | none | NT-core data tables; only used if the strategy persists data |

Probed via `SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename IN (…)` on 2026-05-02: zero collisions with the NT-V3 existing schema.

**Documentation impact**: every reference to `nautilus_orders` / `nautilus_trades` / etc. in HANDOVER + STORAGE_TIERING_PLAN must be corrected to the singular names. This runbook is the source of truth for correct names going forward. Open question: do we want to rename them via NT-core upgrade or accept the singular names? Decision below.

**Decision A — Accept NT-core's native names.** No renaming patches. Cold-archive predicate table is updated using the correct names.

---

## Pre-flight checklist (must complete BEFORE any code change)

### A. Verify NT-core CachePostgresAdapter availability

- [ ] Confirm `nautilus_core/nautilus_trader/cache/adapter.py` defines `class CachePostgresAdapter(CacheDatabaseFacade)` (line 58 in v1.224.0). Verified 2026-05-02.
- [ ] Confirm `PostgresCacheDatabase.connect()` in `nautilus_core/crates/infrastructure/src/sql/cache.rs` reads env vars `POSTGRES_{HOST,PORT,USERNAME,PASSWORD,DATABASE}` (lines 94-110, also `pg.rs:143`). Verified 2026-05-02.
- [ ] Confirm `nautilus_core/schema/sql/tables.sql` uses `CREATE TABLE IF NOT EXISTS` for all 17 tables (idempotent). Verified 2026-05-02.

### B. Apply NT-core schema to live PG (one-time)

NT-core's CachePostgresAdapter does NOT auto-apply schema files on connection — operator must run them once before the canary container starts.

**audit-1 F-WS3-A3 + F-WS3-A5 fix**: schema bootstrap is operator-driven, idempotent.

```bash
# Order matters: types.sql defines enum/composite types referenced by tables.sql
#
# DSN parsing note: passwords may legitimately contain ':', '@', '/', '%'.
# Use Python's urllib.parse so percent-encoding + special chars are handled
# correctly (the prior `awk -F'[:@/]'` form silently truncated such passwords).
PGPASS=$(python3 -c '
import sys, urllib.parse as u
dsn = open(sys.argv[1]).read().strip()
parsed = u.urlparse(dsn)
if parsed.password is None:
    sys.exit("DSN has no password field: " + dsn[:30] + "...")
print(parsed.password)
' /home/neelesh/NT-V3/secrets/trading_ops_dsn.secret)

for f in types.sql tables.sql partitions.sql functions.sql; do
    echo "=== applying $f ==="
    PGPASSWORD="$PGPASS" docker exec -i \
        -e PGPASSWORD="$PGPASS" \
        nt-v3-postgres psql -U nt_trading_ops -d nt_trading -v ON_ERROR_STOP=1 \
        < /home/neelesh/NT-V3/nautilus_core/schema/sql/$f
done

# Verify all 17 tables exist
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c '
    SELECT tablename FROM pg_tables
    WHERE schemaname=$$public$$
      AND tablename IN ($$account$$,$$order$$,$$order_event$$,$$position$$,$$trade$$,
                        $$instrument$$,$$currency$$,$$strategy$$,$$client$$,$$trader$$,
                        $$general$$,$$chain$$,$$account_event$$,$$bar$$,$$quote$$,
                        $$signal$$,$$custom$$)
    ORDER BY tablename;
'
```

Expected: 17 rows. If fewer, halt — investigate which schema file failed.

### C. Decide cold-archive integration (audit-1 F-WS3-C1, C2, C3 — CRITICAL)

The §4d predicate table currently has a **TBD** placeholder for "WS-3 Phase 1" tables. **Phase 1 commit MUST update §4d / cold-archive.sh / hot-tier-trim.sh CTE / pre-commit lint allowlist in the same atomic commit.** Otherwise the next 02:00 UTC cold-archive run after Phase 1 deploy will fail closed (rc=3) on the `RETENTION_TABLES ⊆ ARCHIVE_TABLES` assertion the moment we add NT-core tables to retention, OR will silently never archive them if we forget retention entirely.

### Retention windows decision (locked here, copy into §4d)

**Audit-3 F-A3-1 critical correction**: NT-core's `ts_init` / `ts_event` / `ts_closed` columns are stored as **TEXT** (NT's nanosecond timestamp string format), NOT TIMESTAMPTZ. PostgreSQL `date_trunc('month', text_col)` raises `function does not exist`. The cold-archive partition column MUST be the `created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP` column that NT-core's schema ships on every meaningful table. The reference tables (`general`, `trader`, `account`, `client`, `strategy`, `currency`, `chain`) have NO timestamp column at all and are explicitly excluded from cold-archive.

| Table | Partition col | Retention | Filter | Rationale |
|---|---|---|---|---|
| `"order"` | `created_at` | 180d | `created_at < now() - 180d` | Txn audit; matches NT-V3 `order_events` window |
| `"order_event"` | `created_at` | 180d | `created_at < now() - 180d` | Per-event log |
| `"position"` | `created_at` | 365d | `closing_order_id IS NOT NULL AND created_at < now() - 365d` | CLOSED positions only; matches `live_trades` |
| `"trade"` | `created_at` | 180d | `created_at < now() - 180d` | Fill-level data |
| `"account_event"` | `created_at` | 180d | `created_at < now() - 180d` | Balance change history |
| `instrument` | `created_at` | persistent | n/a — ARCHIVE-ONLY snapshot, never trim | Reference data; small but useful for backtest |
| `general`, `trader`, `account`, `client`, `strategy`, `currency`, `chain` | **NONE** — no timestamp column | n/a | NOT archived; NEVER trim | Pure reference data; pgBackRest covers them; < 1 KB each |
| `"bar"`, `"quote"`, `"signal"`, `"custom"` | DEFER to Phase 2+ | DEFER | DEFER | Not used by `ns4dca-ctl` in Phase 1 |

**Audit-4 F-FINAL-2 scoping note**: NT-core's `"trade"` table has NO `strategy_id` column — it's keyed by `instrument_id` and venue trade ID. So when WS-3 Phase 2+ enables `CachePostgresAdapter` on the other 3 strategy containers (`s1-vd`, `s1-vd-v12-bidir`, `at-v11-ho`), they all write `"trade"` rows interleaved into ONE shared table. **Cold-archive of `"trade"` is therefore GLOBAL, not per-strategy.** That's fine for analytics (a trade is a trade regardless of which strategy fired it) but operators should know: querying `"trade"` won't filter cleanly by strategy without a JOIN to `"order".strategy_id`. The Phase 1 acceptance test plan's Q3 reflects this — counts ALL trades, not ns4dca-ctl trades.

**Audit-4 F-FINAL-3 quoting integration**: `cold-archive.sh` uses `$table` in 6 SQL statement positions (the COPY plus 5 audit/drift queries). Phase 1 commit MUST replace EVERY `$table` use in SQL with `$(quote_table_name "$table")` so reserved-word table names (`order`, `position`) get double-quoted. Pre-commit lint (audit-4 follow-up) should grep for un-quoted `$table` in SQL strings and fail. Track:

```bash
grep -nE 'FROM \$|SELECT \* FROM \$T|UPDATE \$T|INSERT INTO \$T' \
    /home/neelesh/NT-V3/scripts/cold-archive.sh \
    /home/neelesh/NT-V3/scripts/cold-restore.sh
```

Each match must be wrapped with the helper.

Probe to re-confirm before Phase 1 commit (audit-3 — the columns above were probed live on 2026-05-02; re-confirm in case of NT-core schema drift):

```bash
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "
    SELECT table_name, column_name, data_type, is_nullable
      FROM information_schema.columns
     WHERE table_name IN ('order','order_event','position','trade','account_event','instrument')
       AND (column_name LIKE 'ts_%' OR column_name = 'created_at' OR column_name = 'closing_order_id')
     ORDER BY table_name, ordinal_position;
"
```

Expected: every listed table has `created_at TIMESTAMPTZ`; `position` has `closing_order_id TEXT`. If anything differs, halt Phase 1 and update §4d + writer arrays.

### Cold-archive code additions

Add to `scripts/cold-archive.sh` (apply in same Phase 1 commit):

```bash
declare -A ARCHIVE_RETENTION_DAYS=(
    # ... existing entries ...
    [order]=180          # NT-core canonical; quoted in SQL
    [order_event]=180
    [position]=365       # CLOSED only — open positions excluded by predicate
    [trade]=180
    [account_event]=180
    # Persistent (no trim, ARCHIVE-ONLY snapshot):
    [account]=0
    [instrument]=0
    [currency]=0
    [strategy]=0
    [client]=0
    [trader]=0
    [general]=0
    [chain]=0
)

declare -A PARTITION_COLUMNS=(
    # ... existing entries ...
    [order]="created_at"
    [order_event]="created_at"
    [position]="created_at"
    [trade]="created_at"
    [account_event]="created_at"
    # ARCHIVE-ONLY — instrument is the only reference table with a timestamp
    [instrument]="created_at"
    # Reference tables WITHOUT created_at (general, trader, account, client,
    # strategy, currency, chain) are NOT in this array — fail-closed pre-flight
    # accepts them being absent because they're also absent from RETENTION_TABLES.
    # ... etc ...
)

declare -A ARCHIVE_PREDICATES=(
    # NOTE: order and position are reserved words; SQL must use double-quotes.
    # Bash array key cannot contain quotes, but we substitute "$table" through
    # `quote_table_name()` helper before injecting into SQL.
    [order]="date_trunc('month', created_at)::date = '\$part' AND created_at < now() - INTERVAL '180 days'"
    [order_event]="date_trunc('month', created_at)::date = '\$part' AND created_at < now() - INTERVAL '180 days'"
    [position]="date_trunc('month', created_at)::date = '\$part' AND closing_order_id IS NOT NULL AND created_at < now() - INTERVAL '365 days'"
    [trade]="date_trunc('month', created_at)::date = '\$part' AND created_at < now() - INTERVAL '180 days'"
    [account_event]="date_trunc('month', created_at)::date = '\$part' AND created_at < now() - INTERVAL '180 days'"
    # ARCHIVE-ONLY snapshot (no age filter)
    [instrument]="date_trunc('month', created_at)::date = '\$part'"
)

# Quoting helper (audit-1 F-WS3-D1 detail): NT-core uses reserved words.
# psql COPY (...) needs the table name quoted. Add to cold-archive.sh:
quote_table_name() {
    local t="$1"
    case "$t" in
        order|position|user|group|role) echo "\"$t\"" ;;
        *) echo "$t" ;;
    esac
}

# Use $(quote_table_name "$T") in COPY syntax:
\COPY (SELECT * FROM $(quote_table_name "$T") WHERE $pred ORDER BY $col) TO STDOUT ...
```

Bump every new row's `predicate_canonical_v=1` baseline; bump existing entries' `predicate_canonical_v` ONLY if their predicates are also being edited (they aren't in Phase 1).

Add matching `UNION ALL` blocks to `scripts/hot-tier-trim.sh` §4f CTE for each table that has a retention window > 0 days (i.e. order, order_event, position, trade, account_event — NOT the persistent reference tables).

Update `scripts/validate-storage-predicates.sh`:
- Add new canonical predicates to the lint expected-strings array
- Add NT-core table name allowlist so the lint catches missing quoting

---

## Configuration changes — ns4dca-ctl

### D. Strategy config (audit-1 F-WS3-A1)

Edit `/home/neelesh/Nautilus_Strategies/strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml`:

```yaml
nt:
  # ... existing exec_engine / risk_engine / data_engine sections ...

  # WS-3 Phase 1 (audit-1 F-WS3-A1): enable NT-core's CachePostgresAdapter
  # so cache state writes through to canonical PG tables (order, position,
  # trade, account, instrument, currency, ...). The bridge actor's
  # _project_cache_to_pg → live_trades projection continues to run during
  # Phase 1-3 in parallel; Phase 4 cuts over reads to the canonical tables.
  cache:
    database:
      type: postgres
      # Connection plumbing: NT-core reads POSTGRES_* env vars at connect()
      # time. Env vars are injected at the docker-compose service level so
      # this config doesn't carry secrets. See compose stanza below.
```

### E. Compose env injection (audit-1 F-WS3-A4 — chosen pattern)

NT-core's `PostgresCacheDatabase.connect()` reads exactly these env vars:
- `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USERNAME`, `POSTGRES_PASSWORD`, `POSTGRES_DATABASE`

We do NOT use PGPASSFILE here (cold-archive uses it; NT-core doesn't read it).

**Audit-2 F-A2-3 resolution**: docker-compose's `secrets:` directive bind-mounts files to `/run/secrets/<name>`, NOT env vars. So we need an entrypoint shim that reads `/run/secrets/pg_password` into `POSTGRES_PASSWORD` before exec-ing the strategy runner. The chosen pattern (matches the project's secrets policy: secrets stay as files; entrypoints export them):

1. **Add to `docker-compose.yml`** `nt-v3-ns4dca-ctl` service:

   ```yaml
     nt-v3-ns4dca-ctl:
       # ... existing fields ...
       environment:
         # ... existing strategy env ...
         # WS-3 Phase 1: NT-core CachePostgresAdapter connection (audit-1 F-WS3-A1).
         POSTGRES_HOST: nt-v3-postgres
         POSTGRES_PORT: "5432"
         POSTGRES_USERNAME: nt_trading_ops
         POSTGRES_DATABASE: nt_trading
         # POSTGRES_PASSWORD is sourced from /run/secrets/pg_password by the
         # entrypoint shim (see Dockerfile.entrypoint below).
       secrets:
         - pg_password   # binds /run/secrets/pg_password (file, not env)
   ```

2. **Add or extend the strategy entrypoint** (`Nautilus_Strategies/strategies/shared/entrypoint.sh` or per-strategy) so it reads the secret file into env BEFORE exec-ing the runner:

   ```sh
   #!/bin/sh
   set -e
   if [ -f /run/secrets/pg_password ] && [ -z "$POSTGRES_PASSWORD" ]; then
       export POSTGRES_PASSWORD="$(cat /run/secrets/pg_password)"
   fi
   exec "$@"
   ```

3. **Verify the password file + top-level secrets declaration exist** before Phase 1 deploy (audit-3 F-A3-5):

   ```bash
   # Password secret file present + non-empty
   test -s /home/neelesh/NT-V3/secrets/pg_password.secret \
       || { echo "FATAL: pg_password.secret missing or empty"; exit 1; }

   # docker-compose.yml has top-level `secrets:` block declaring pg_password.
   # The service-level `secrets:` reference only works if the top-level
   # declaration exists.
   grep -qE '^secrets:' /home/neelesh/NT-V3/docker-compose.yml \
       && grep -A 5 '^secrets:' /home/neelesh/NT-V3/docker-compose.yml | grep -q '^  pg_password:' \
       || { echo "FATAL: top-level secrets:/pg_password block missing from docker-compose.yml"; exit 1; }
   ```

This pattern: (a) keeps secrets as files (project policy), (b) hands NT-core the env vars it actually reads, (c) uses the existing `pg_password` secret (same as the postgres superuser; trading_ops shares this password per `secrets/trading_ops_dsn.secret`). The blast-radius concerns from audit-3 F-SEC-5 still apply — a dedicated PoLP `nt_cache` PG role is documented as a future hardening item, not a Phase 1 prerequisite.

---

## Bridge/cache coexistence — TRANSIENT, NOT PERMANENT (clarification)

**The dual-writer state is ONLY active during Phases 1-3.** It's the standard expand-contract migration pattern, not an architectural flaw:

| Phase | Bridge writes `live_trades` | NT-core writes canonical | Bridge reads from |
| --- | --- | --- | --- |
| 1-3 (canary + expand + backfill) | ✅ yes | ✅ yes (this is the dual-write) | `live_trades` |
| 4 (cut reads) | ✅ yes | ✅ yes | `"position"` (or VIEW) |
| 5 (stop dual-write) | ❌ disabled | ✅ yes | `"position"` |
| 6 (drop legacy) | ❌ — `live_trades` table dropped | ✅ yes (sole writer) | `"position"` |

End-state: NT-core canonical tables are sole truth, bridge becomes a permanent READER for reconciliation / NUI / kill-switch / Telegram-relay roles. Dual-write is the safety net that lets us cut over without big-bang risk.

The risks below apply only during Phases 1-3 (the migration window). They are accepted trade-offs for that window — but they ARE real and need explicit mitigation, not just "we'll be careful."

## Coexistence model with WS-2 (audit-1 F-WS3-B1, B2, B3)

During Phase 1-3, BOTH write paths run in parallel against the SAME source-of-truth (NT cache state).

### Concurrency analysis

| Event | WS-2 path (existing) | WS-3 path (new) |
|---|---|---|
| Cache mutation (e.g. order placed) | Bridge actor `_project_cache_to_pg` writes row to `live_trades` | NT-core `CachePostgresAdapter.add_order()` writes row to `"order"` |
| Different tables | ✓ no row-level race | (`live_trades` vs `"order"`) |
| Both reads from cache | ✓ no source-of-truth conflict | cache is the single shared input |
| Both projections fire | ✓ independent | on different MessageBus events, no ordering guarantee needed |

**The two paths share no PG row.** Bridge writes to `live_trades` row id N; NT-core writes to `"order"` row keyed by `client_order_id`. They cannot collide.

### Reconciliation cycle semantics (audit-1 F-WS3-B2)

The bridge's reconciliation cycle (every 60 s) compares cache vs PG `live_trades`. With NT-core's CachePostgresAdapter active, the cache STILL is the live source — NT-core writes cache → PG asynchronously, but the cache itself remains the bridge actor's input. The reconciliation cycle is unchanged.

### Bridge reads (audit-1 F-WS3-B3)

The bridge actor's read path continues to hit `live_trades` during Phase 1-3. Phase 4 will cut the read to `"position"` (or a VIEW). Until then, bridge sees only the WS-2 projection — Phase 1 is purely additive.

---

## Strategy container lifecycle (audit-1 F-WS3-D1, D2, D3, D4)

### Pre-deploy snapshot (mandatory)

Capture WS-2 projection state immediately before container restart so we can compare:

```bash
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "
    SELECT id, strategy, symbol, qty, recon_status, nt_position_id
      FROM live_trades
     WHERE strategy = 'ns4dca_ctl' AND status = 'open'
     ORDER BY id;
" | tee /tmp/ns4dca-pre-phase1-snapshot-$(date -u +%Y%m%dT%H%M%SZ).txt
```

Expected: 7 open positions per HANDOVER (AAVE, LA, AXL, BLUR, FIL, STRK, ZRO).

### Container restart sequencing

```bash
# 1. Pull latest config + ensure cold-archive integration is committed
git status  # must be clean
git log -1 --oneline  # confirm Phase 1 commit on top

# 2. Restart only the canary
docker compose restart nt-v3-ns4dca-ctl

# 3. Tail logs for Cache* / Postgres* / DDL errors during boot
docker logs -f --since 5m nt-v3-ns4dca-ctl 2>&1 | grep -iE "cache|postgres|database|error"
```

### State recovery on first boot

NT-core CachePostgresAdapter's `__init__()` calls `PostgresCacheDatabase.connect()`. On first boot:

1. CachePostgresAdapter runs `load()` against the `general` table — empty on first run, returns no rows.
2. NT-core's strategy boot then calls `live.execution_engine._reconcile_state()` which queries the venue (Binance) for open positions and fills.
3. Native-report adoption (patch 03 in `nautilus_core/PATCHES.md`) populates the cache.
4. CachePostgresAdapter writes those cache entries to PG `"position"` / `"order"` / etc.

Result: NT-core canonical tables get filled by venue-query, NOT by reading from `live_trades`. The two state stores converge from the SAME venue source. **Verify convergence after 24h soak (see test plan).**

### Open-position migration (audit-1 F-WS3-D2)

Phase 1 does NOT migrate WS-2 `live_trades` → NT-core `"position"`. Migration happens in Phase 3 (backfill). For Phase 1, the canary's `"position"` table fills only via venue-reconcile + new-fills. The 7 existing open positions in `live_trades` are projected from cache; they should appear in `"position"` after the boot reconcile completes (because they're in the cache, which CachePostgresAdapter writes through).

---

## NT-core out-of-tree patch interactions (audit-1 F-WS3-E1, E2)

| Patch | Interaction with Phase 1 |
|---|---|
| **01** SPOT wallet → PositionStatusReport synthesis | Active. Bridges Binance SPOT wallet API → NT's reconcile path. Does not touch CachePostgresAdapter directly; positions populated via reconcile end up in the cache, then in `"position"` via the new path. ✓ Compatible. |
| **02** REVERTED — log-truth replaced this | N/A |
| **03** Native-report adoption in LiveExecutionEngine | Active. The reconcile-then-adopt-native-report path produces cache entries; CachePostgresAdapter persists them. ✓ Compatible. The PATCHES.md note at line 468 (the canary stablecoin filter check) is a Phase 1 verification step — see test plan. |

**No new patches needed for Phase 1.** Pristine `v1.224.0` `CachePostgresAdapter` is sufficient.

**Test coverage probe**:

```bash
grep -rn "CachePostgresAdapter\|PostgresCacheDatabase" \
    /home/neelesh/NT-V3/nautilus_core/tests/ \
    /home/neelesh/NT-V3/nautilus_core/crates/infrastructure/tests/ 2>&1 | wc -l
# Expected: > 20 (NT-core has decent coverage). If < 5: red flag, consider
# canary-soak duration extension to compensate.
```

---

## Test plan — 24h canary soak

### Acceptance criteria (audit-1 F-WS3-F4 — quantified)

After 24 h with `ns4dca-ctl` running on the new config, ALL of these MUST hold:

| Check | Pass condition |
|---|---|
| Container health | `docker ps` shows ns4dca-ctl healthy with uptime > 24 h, no restarts |
| Cache write latency | `docker logs nt-v3-ns4dca-ctl 2>&1 \| grep -i "cache.*write\|database"` shows no errors and median latency < 50 ms |
| `"position"` row count vs `live_trades` open | Within ±1 row (ts skew between writes) |
| Per-position parity | For each `live_trades.id` in the pre-deploy snapshot, exactly one row exists in `"position"` with matching `quantity` (within 0.0001%) and matching `instrument_id` |
| `"order"` activity | New orders placed during the 24h window appear in BOTH `"order"` and `live_trades` (where applicable) within 5s of each other |
| Bridge reconciliation | reconciliation_log rows continue to be quiet OR reflect known events; no new `severity='ERROR'` rows |
| Cold-archive run at 02:00 UTC | rc=0 (no rc=3 fail-closed; nautilus tables in §4d → no surprise) |
| Cold-archive sees nautilus tables | `cold_archive_log` shows `table_name IN ('order','order_event','position','trade','account_event')` rows IF any rows are old enough to qualify (probably 0 on day-1; predicate windows are 180-365d) |

### Hourly verification queries (run at T+0, +6, +12, +18, +24)

```sql
-- Q1: live_trades vs position parity
SELECT 'live_trades_open' AS source, count(*) AS n
  FROM live_trades WHERE strategy = 'ns4dca_ctl' AND status = 'open'
UNION ALL
SELECT 'nt_position_open' AS source, count(*) AS n
  FROM "position" WHERE quantity != 0
    AND strategy_id = 'S11-ns4dca-ctl-001';  -- adjust to actual strategy_id

-- Q2: per-position match (set-equality on instrument_id + qty rounded)
WITH lt_open AS (
    SELECT symbol AS instrument_short, qty
      FROM live_trades
     WHERE strategy = 'ns4dca_ctl' AND status = 'open'
), pos_open AS (
    SELECT split_part(instrument_id, '.', 1) AS instrument_short, quantity AS qty
      FROM "position"
     WHERE quantity != 0 AND strategy_id = 'S11-ns4dca-ctl-001'
)
SELECT * FROM lt_open EXCEPT SELECT * FROM pos_open
UNION ALL
SELECT * FROM pos_open EXCEPT SELECT * FROM lt_open;
-- Expected: 0 rows. Any output indicates divergence.

-- Q3: NT-core write rate sanity check (audit-3 F-A3-3 fix: ts_init is TEXT in
-- nanoseconds; comparison against now() - INTERVAL fails. Use created_at, the
-- TIMESTAMPTZ default-now column NT-core ships on every meaningful table).
SELECT count(*) FROM "order" WHERE created_at > now() - INTERVAL '1 hour';
SELECT count(*) FROM "trade" WHERE created_at > now() - INTERVAL '1 hour';
SELECT count(*) FROM "position" WHERE created_at > now() - INTERVAL '1 hour';
```

### Monitoring (audit-1 F-WS3-F3)

- **Telegram alert hook**: extend the existing `nt-v3-telegram-relay` (or add a 5-min cron in `nt-v3-backup-scheduler` crontab) that runs Q1 above and alerts if `|n_diff| > 1`. Implementation: small bash script in `scripts/ws3-phase1-soak-monitor.sh` that runs as part of the scheduler (NOT inside the strategy container).
- **Container log scrape**: any `ERROR` line in ns4dca-ctl's logs for the 24h window with substrings `cache`, `postgres`, `connect_pg`, `pool` is a soak failure signal.

### Stablecoin verification (PATCHES.md line 468)

Once `"position"` is populated, verify it contains NO stablecoin rows (USDT, USDC, BUSD, FDUSD, TUSD, etc.):

```sql
SELECT instrument_id, quantity FROM "position"
 WHERE instrument_id ~* '(USDT|USDC|BUSD|FDUSD|TUSD)$';
-- Expected: 0 rows. Any row indicates patch 01's stablecoin filter is leaking.
```

### Phase 1 success → Phase 2 trigger (audit-2 F-G2-4)

Phase 1 is **complete and Phase 2 is unblocked** when ALL of the following hold for 24 consecutive hours:

1. **All 8 acceptance-criteria checks** in the table above PASS continuously (sample at T+0, +6, +12, +18, +24 — any FAIL anywhere restarts the 24h clock)
2. **Stablecoin verification** returns 0 rows
3. **Zero rollback events** during the soak window
4. **At least one full trade lifecycle** (new order → fill → close) observed in the 24 h on `ns4dca-ctl`, with parity across `live_trades` and `"order"` / `"position"` / `trade`
5. **First-night cold-archive** runs at 02:00 UTC after Phase 1 deploy with `rc=0` AND adds rows for the new NT-core canonical tables (or correctly skips them with no eligible months)

Once met, document Phase 1 completion as a CHANGELOG `[3.1.13]` entry with the soak start/end timestamps, then write the Phase 2 plan (extend CachePostgresAdapter to the other 3 strategy containers — `s1-vd`, `s1-vd-v12-bidir`, `at-v11-ho` — one at a time, using this same runbook as the per-strategy template).

---

## Rollback procedure (audit-1 F-WS3-D4)

If any of the acceptance criteria fail during the 24h soak, OR if container health degrades:

```bash
# 1. Stop the canary IMMEDIATELY
docker compose stop nt-v3-ns4dca-ctl

# 2. Revert the config + cold-archive changes
git revert <PHASE1_COMMIT_SHA>
git push origin Test

# 3. Rebuild any image artifacts and restart canary
docker compose build nt-v3-ns4dca-ctl  # if Dockerfile changed; usually no
docker compose up -d nt-v3-ns4dca-ctl

# 4. Verify rollback restored old behavior
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "
    SELECT count(*) FROM live_trades WHERE strategy='ns4dca_ctl' AND status='open';
"
# Should still match the pre-deploy snapshot count.

# 5. NT-core "position"/"order" tables remain on disk but are no longer
# being written. They can be DROPPED or kept as artifacts for debugging.
# Recommended: keep them until Phase 1 retry is planned (the cold-archive
# entries will pick them up automatically once the next cold-archive runs).
```

**Rollback risk**: zero data loss. WS-2's `live_trades` projection continued running through Phase 1 — any state Phase 1 missed is still in `live_trades`. Cache is the canonical source; both projections re-read from cache, so a restart is benign.

---

## Phase 1 commit / merge order (CRITICAL)

The audit-1 F-WS3-C1 finding mandates that ALL of these land in **one atomic commit** so that the next 02:00 UTC cold-archive doesn't trip rc=3:

1. NT-core schema applied to live PG (operator step §B above; runs once before commit lands)
2. `scripts/cold-archive.sh` — ARCHIVE_RETENTION_DAYS + PARTITION_COLUMNS + ARCHIVE_PREDICATES + PREDICATE_CANONICAL_VERSIONS extended
3. `scripts/cold-archive.sh` — `quote_table_name()` helper added; COPY uses it
4. `scripts/hot-tier-trim.sh` — UNION ALL CTE blocks for order/order_event/position/trade/account_event added with retention=180d-365d
5. `scripts/validate-storage-predicates.sh` — expected-strings array updated
6. `docs/STORAGE_TIERING_PLAN.md` §4d — TBD rows replaced with concrete predicates from the table above
7. `docs/sys_docs/STORAGE_TIERING.md` Layer 1 — table list updated to mention NT-core tables
8. `docs/WS3_PHASE1_RUNBOOK.md` — finalized (this doc)
9. `Nautilus_Strategies/.../ns4dca_ctl_nt_config.yaml` — `cache.database` block enabled (separate repo; see [feedback_strategies_separate_repo.md])
10. `docker-compose.yml` — `POSTGRES_*` env vars added to ns4dca-ctl service
11. `CHANGELOG.md` `[3.1.13]` entry — WS-3 Phase 1 canary deploy

Lint MUST pass before commit: `bash scripts/validate-storage-predicates.sh`. If it fails, the §4d / writer / trim drift detector caught a mistake — fix before merging.

---

## Out-of-scope for Phase 1

Phase 1 is the canary deploy ONLY. Explicitly NOT in scope:

- Migrating existing `live_trades` rows to `"position"` (Phase 3)
- Cutting bridge actor reads to `"position"` (Phase 4)
- Disabling `_project_cache_to_pg` (Phase 5)
- Dropping `live_trades` (Phase 6)
- Onboarding the other 3 strategy containers (Phase 2)
- Adding `bar` / `quote` / `signal` / `custom` to cold-archive (deferred)
- Dedicated PoLP `nt_cache` PG role (audit-3 F-SEC-5 hardening pass)

---

## Known bugs & mitigations catalog (audit-2026-05-02)

This catalog enumerates every defect/risk surfaced by the four adversarial-audit rounds + the post-audit Risk 2/3/5 verification. Bugs are partitioned into 4 categories. Implementation status reflects state at runbook publication time; graduate/defer decisions are pinned per-bug.

### Category A — NT-core CachePostgresAdapter bugs (Python + Rust source)

| ID | Bug | Source location | Severity | Phase 1 impact | Fix status |
|----|---|---|---|---|---|
| **B-1** | Inverted `if config:` conditional silently overwrites every user-supplied `CacheConfig` field | `nautilus_core/nautilus_trader/cache/adapter.py:63` | LOW (silent) | None — we use defaults; env vars carry connection | **Defer** — proposed as patch 04 Tier 3 (NOT implemented for Phase 1) |
| **B-2** | `PostgresCacheDatabase.connect()` called with no args | `adapter.py:66` | LOW (by design upstream) | None — env vars route works | **Workaround in runbook §E** (env vars). True fix bundled with B-1 in deferred patch 04 Tier 3 |
| **B-3** | `super().__init__(config)` propagates the post-overwrite default | `adapter.py:65` | LOW | None | **Defer** with B-1 |
| **B-4** | `drain_buffer` on ANY query error: `log::error!`, drop the message, no retry, no re-queue | `crates/infrastructure/src/sql/cache.rs:1019` | **HIGH** (silent drift) | A 30-second PG bounce loses every cache→PG write that happened during the window. NT-core canonical tables silently drift from cache. | ✅ **APPLIED — Patch 04 Tier 2** observability fix (`CACHEPG_DROP_QUERY` structured token). **Tier 3 retry deferred** (see "Why we're not patching B-4 root cause now" below) |
| **B-5** | `process_commands` `.await.unwrap()` on initial `connect_pg` panics if PG isn't ready when strategy boots; channel becomes a black hole | `cache.rs:119` | **HIGH** (silent strategy break) | Strategy boots dead-channel if compose `depends_on: postgres: condition: service_healthy` fails to gate properly | ✅ **APPLIED — Patch 04 Tier 1**: bounded retry loop (5 × 2 s = 10 s ceiling); on exhaustion task exits cleanly so sender gets `SendError` instead of dead-channel |
| **B-6** | `close()` graceful drain works but only if `dispose()` is actually called within container shutdown grace period (default 10 s SIGTERM) | `cache.rs:close()` + Python `dispose()` | LOW | Last few cache writes may be lost on `docker compose stop` if grace period exceeded | **Workaround**: extend compose `stop_grace_period` to 30 s for strategy services |

### Category B — Cross-system risks during Phases 1-3 dual-write

| ID | Risk | Verified | Phase 1 impact | Fix status |
|----|---|---|---|---|
| **R-2** | CachePostgresAdapter has no F-13-equivalent reconnect-on-PG-bounce | YES — direct source-code audit (B-4 + B-5) | **HIGH** if PG bounces during 24 h soak | **Patch 04 Tiers 1+2 partially mitigate** (panic→retry on init; structured drop log → Telegram alert). Tier 3 root-cause fix deferred. **Operational mitigation**: pause `cold-archive` and `hot-tier-trim` cron during the 24h Phase 1 soak window so we don't induce PG locks |
| **R-3** | `closing_order_id` may not be set on patch-03 native-report path | RESOLVED for Phase 1 | None | NT-core default `generate_missing_orders=True` → reconcile synthesizes MARKET fill → `Position.apply` sets `closing_order_id` per `position.pyx:623`. Confirmed via NT-core source audit. **Phase 2 watchpoint**: any strategy that overrides `generate_missing_orders=False` re-introduces zombie-row failure mode. Add lint check before Phase 2. |
| **R-5** | Cross-strategy phantom adoption via patch-03 per-instrument query | RESOLVED for Phase 1 | None | ns4dca-ctl is the sole spot strategy on the shared spot account; patch-03 cannot adopt foreign positions because none exist. **Phase 2 BLOCKER**: the 3 perp strategies share the perp account; before Phase 2 onboards any of them, the bridge log-truth filter MUST be ported into NT-core (out-of-tree patch 05) OR perp strategies must be moved to separate sub-accounts. |
| **R-6** (NEW) | Compose `depends_on: condition: service_healthy` may not gate strongly enough; postgres healthcheck reports healthy before pg_isready accepts WAL archiver connections | OBSERVATIONAL — see audit-3 cluster restart timing | LOW with B-5 fix | **Patch 04 Tier 1** retry loop converts this from a panic to a 10-s retry window |

### Category C — Schema + naming bugs caught + already fixed

| ID | Bug | Caught | Fix landed in commit |
|----|---|---|---|
| **C-1** | NT-core uses singular table names (`account`, `"order"`, `"position"`...) NOT `nautilus_*`-prefixed as HANDOVER claimed | audit-3 | ✅ `48a26b1` — HANDOVER + STORAGE_TIERING_PLAN §4d + WS3_PHASE1_RUNBOOK |
| **C-2** | NT-core's `ts_init`/`ts_event`/`ts_closed` are TEXT (NT nanosecond strings), not TIMESTAMPTZ — `date_trunc` fails | audit-3 | ✅ `48a26b1` — switched all NT-core archive/trim predicates to use `created_at TIMESTAMPTZ` |
| **C-3** | Reference tables (`general`, `trader`, `account`, `client`, `strategy`, `currency`, `chain`) have NO timestamp column | audit-3 | ✅ `48a26b1` — excluded from cold archive (pgBackRest covers them) |
| **C-4** | `order`, `position` are PG reserved words; SQL must double-quote | audit-3 F-FINAL-3 | ✅ Pending Phase 1 commit — `quote_table_name()` helper added; integrated into 3 SQL sites in `cold-archive.sh` + `INSERT_INTO` in `cold-restore.sh` + UNION ALL blocks in `hot-tier-trim.sh` |
| **C-5** | `trade` has no `strategy_id` column — archive scope is global, not per-strategy | audit-4 F-FINAL-2 | ✅ `48a26b1` — documented in runbook scoping note |
| **C-6** | docker-compose `secrets:` directive bind-mounts files, NOT env vars | audit-2 F-A2-3 | ✅ `48a26b1` — runbook §E entrypoint shim pattern |

### Category D — Operational bugs in Stage 4/6 implementation already fixed

| ID | Bug | Where caught | Fix commit |
|----|---|---|---|
| **D-1** | `pgbackrest restore` produces `postgresql.auto.conf` with `restore_command = ... --pg1-path=/restore-target` referencing in-restore-container path; runtime PG aborts with "invalid checkpoint record" | Stage 6 Drill 1 first execution | ✅ `f2ebd4c` — sed-fix `auto.conf` post-restore + runtime bind-mount of pgBackRest repo + config |
| **D-2** | `--type=immediate` needed for clean drill (avoids WAL replay through chain) | Stage 6 Drill 1 | ✅ `f2ebd4c` |
| **D-3** | `psql_q_alert <<EOF` wrapper buffered entire COPY output in memory, OOM'd 128m container on 386k-row partitions | Stage 4 backfill smoke 2026-05-02 | ✅ `0f65031` — refactored to stream `psql \| zstd` directly (no `$()` capture); bumped scheduler `mem_limit: 128m → 512m` |
| **D-4** | `data/cold-archive` rm-rf'd → docker auto-recreates root-owned → silent permission denied | audit-4 F-BOUND-7 | ✅ `0f65031` — write-probe pre-flight + rc=4 |

### Why we're not patching B-4 root cause (Tier 3) NOW

**Reframe**: during Phase 1-3 dual-write, NT cache is the source of truth. If `drain_buffer` drops a write, the CACHE STAYS CORRECT. The bridge keeps writing `live_trades` from cache (parallel, independent). Only NT-core canonical tables drift from cache. So:

- **NOT data loss** (cache has truth + bridge has parallel projection)
- **IS drift** (NT-core `"position"` lags cache by however long PG was unhealthy)
- **Detected** by Q1 parity check during 24 h soak (`live_trades` count vs `"position"` count > ±1 → soak fails)
- **Self-heals** on strategy restart (`load()` re-projects cache into PG, but may be stale if cache itself was lost — see B-6)

For **Phase 4+** (when bridge cuts reads to NT-core canonical), drift becomes user-visible and Tier 3 retry OR an anti-drift sweep becomes mandatory. Defer the decision to Phase 4 prep — gives us another 4-6 weeks of operational data on Phase 1+2 to inform the right shape (Rust retry vs Python sweep vs both).

**Tier 3 risk surface that argues for deferral**:
- `DatabaseQuery` enum is move-consumed in match arms; retries need Clone (memory cost, ~few KB per query × queue depth)
- Idempotency must be per-query-class audited (most use `INSERT ... ON CONFLICT DO UPDATE` — idempotent — but not all)
- Each retry doubles network round-trips; under cascading PG slowness, retry layer can amplify load
- 100+ LOC Rust fork with permanent maintenance burden across NT-core upgrades

---

## Patch 04 verification checklist

> **Status (2026-05-02)**: Tier 1 (B-5 init retry) and Tier 2 (B-4
> observability) are **APPLIED** at commit `97dafd4` (NT-V3 `Test`
> branch); the matching patch entry lives in
> [`nautilus_core/PATCHES.md`](../nautilus_core/PATCHES.md). Tier 3
> (B-4 root-cause retry/back-off) is intentionally **DEFERRED** —
> rationale in §"Why we're not patching B-4 root cause now" below; the
> graduate/defer decision is pinned for _before_ WS-3 Phase 4. This
> section is a verification checklist for the canary deploy, not an
> implementation plan.

### Pre-deploy verification

- [x] Rust toolchain present in build env — verified during `97dafd4`
- [x] `cd nautilus_core && cargo check --workspace` — green at `97dafd4`
- [x] Source SHA pinned in [`nautilus_core/PATCHES.md`](../nautilus_core/PATCHES.md) for reversibility

### Tier 1 — `process_commands` init retry (B-5)  ✅ APPLIED at `97dafd4`

- [x] `crates/infrastructure/src/sql/cache.rs:119` rewritten with bounded retry loop (5 × 2 s = 10 s ceiling)
- [x] On retry exhaustion the spawned task exits cleanly so the channel-sender path observes `SendError` instead of a dead channel
- [x] `cargo build --workspace` clean at `97dafd4`

**Verification on canary**:

Patch 04 caps the init retry at 5 attempts × 2 s = 10 s ceiling, after which the
`process_commands` task exits cleanly and the channel-sender path observes
`SendError`. The smoke test must stay inside that 10 s window OR add an
explicit recovery step — there's no auto-retry past exhaustion.

- [ ] **Path A (within retry window)**: stop `nt-v3-postgres`; start `nt-v3-ns4dca-ctl`. Within 10 s, bring `nt-v3-postgres` back up. Expected: strategy logs show `"[CachePG init] attempt N/5"` retry lines, no panic, then exactly one success line and writes resume. Compare row counts in `"order"` / `"position"` before vs after.
- [ ] **Path B (past retry window)**: stop `nt-v3-postgres`; start `nt-v3-ns4dca-ctl`. Wait > 10 s so the retry loop exhausts. Expected: strategy logs show all 5 `"[CachePG init] attempt N/5"` lines and a clean task exit (no panic, no traceback). Bring PG back. Then **restart** `nt-v3-ns4dca-ctl` (`docker compose restart nt-v3-ns4dca-ctl`) — the dead channel only resolves on restart, not on PG returning. Confirm writes resume after the restart.
- [ ] Both paths: no `panicked at 'called \`Result::unwrap()\` on an \`Err\` value'` lines in the strategy log (that was the pre-Patch-04 failure mode).

- [x] `cmd_type_str(&DatabaseQuery) -> &'static str` helper added
- [x] `sqlx_pgcode(&anyhow::Error) -> Option<&str>` helper added
- [x] `cache.rs:1019` emits `log::error!("CACHEPG_DROP_QUERY type={} pgcode={:?} msg={:?}", …)` with `cmd_type` captured before the match arms consume `cmd`
- [x] `cargo build --workspace` clean at `97dafd4`

**Verification on canary**:

- [ ] Kill PG mid-write (e.g. `docker compose restart postgres`) → confirm `CACHEPG_DROP_QUERY` lines appear in `nt-v3-ns4dca-ctl` logs with non-empty `type=` and `pgcode=` fields.
- [ ] Confirm the telegram-relay scraper picks up `CACHEPG_DROP_QUERY` and posts a Telegram alert (relay container regex was updated alongside `97dafd4`; if it wasn't, that's a Phase 1 follow-up).

### Tier 3 — root-cause retry/back-off (B-4)  ⏳ DEFERRED

- [ ] **Decision pinned** for before WS-3 Phase 4 (when bridge reads cut to NT-core and drift becomes user-visible). Rationale: see §"Why we're not patching B-4 root cause now" below. Pre-Phase-4 this section graduates to either "build retry-with-backoff in Rust", "build periodic anti-drift sweep in Python", or "accept Q1-style operator-monitored drift detection".
- [ ] Tier 2 + R-2 operational mitigation (pause cold-archive + hot-tier-trim crons during the 24 h soak) cover Phase 1 risk.

### Forward-port smoke  ✅

- [x] `scripts/validate-storage-predicates.sh` PASS at `97dafd4` and re-run at every subsequent batch (last run: `c0fd5a1` review batch).

---

## Phase 1 deploy checklist (after patch 04 lands)

### T-30 min — pre-deploy verification

- [ ] Patch 04 committed and pushed; latest NT-core build picked up by ns4dca-ctl image (rebuild if needed: `docker compose build nt-v3-ns4dca-ctl`)
- [ ] `validate-storage-predicates.sh` passes
- [ ] Pre-deploy snapshot of `live_trades` open positions on ns4dca-ctl:
  ```bash
  docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "
      SELECT id, strategy, symbol, qty, recon_status, nt_position_id
        FROM live_trades
       WHERE strategy = 'ns4dca_ctl' AND status = 'open'
       ORDER BY id;
  " | tee /tmp/ns4dca-pre-phase1-snapshot-$(date -u +%Y%m%dT%H%M%SZ).txt
  ```
- [ ] PAUSE cold-archive cron for the 24h soak window (mitigation for B-4 / R-2):
  ```bash
  # Comment out the `0 2 * * *` cold-archive line in postgres/scheduler/crontab
  # AND the `30 5 * * *` hot-tier-trim line.
  # Operator commits the change with message: "chore(scheduler): pause cold-archive + trim crons during WS-3 Phase 1 24h soak"
  # Restart scheduler: docker compose restart nt-v3-backup-scheduler
  ```
- [ ] Confirm `secrets/pg_password.secret` is non-empty + readable (compose `secrets:` directive needs it)
- [ ] Confirm Telegram relay is up + `CACHEPG_DROP_QUERY` scraper rule is loaded

### T-0 — deploy

- [ ] **In Strategies repo**: edit `S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml` to add `cache.database` block per runbook §D
- [ ] **In Strategies repo**: extend the strategy entrypoint shim per runbook §E (read `/run/secrets/pg_password` → `POSTGRES_PASSWORD`)
- [ ] Commit + push Strategies repo
- [ ] **In NT-V3 repo**: edit `docker-compose.yml` to add `POSTGRES_HOST/PORT/USERNAME/DATABASE` env vars + `secrets: - pg_password` to nt-v3-ns4dca-ctl service
- [ ] Commit + push NT-V3 repo
- [ ] Rsync Strategies → user_data/strategies (per project policy)
- [ ] `docker compose up -d nt-v3-ns4dca-ctl` (recreates container with new env + config)
- [ ] Tail logs immediately:
  ```bash
  docker logs -f --since 1m nt-v3-ns4dca-ctl 2>&1 | grep -iE "cache|postgres|database|connect_pg|panic|error"
  ```

### T+0 to T+5 min — boot verification

- [ ] Container reaches healthy state
- [ ] No `panic` lines in logs
- [ ] No `CACHEPG_DROP_QUERY` lines (any indicates PG instability or schema mismatch — abort + investigate)
- [ ] At least 1 successful psql connection from strategy to PG (visible in PG logs at `nt-v3-postgres`)
- [ ] Strategy reaches `RUNNING` state (visible in standard logs)

### T+5 min to T+24 h — soak

- [ ] At T+0, T+6 h, T+12 h, T+18 h, T+24 h: run Q1, Q2, Q3 from runbook test plan; record results
- [ ] Q1 row-count delta: 0 ± 1 acceptable; > 1 sustained = soak failure → rollback
- [ ] Q2 set-symmetric-difference: must return 0 rows
- [ ] Q3 NT-core write rate: > 0 rows/hour confirms writes are landing
- [ ] No Telegram alerts for `CACHEPG_DROP_QUERY` during the window
- [ ] No container restarts of nt-v3-ns4dca-ctl during the window
- [ ] At least 1 complete trade lifecycle observed (new order → fill → close) with parity across `live_trades` and `"order"`/`"position"`/`trade`

### T+24 h — graduation decision

- [ ] All 8 acceptance criteria from runbook §"Phase 1 success → Phase 2 trigger" met
- [ ] Stablecoin verification (PATCHES.md line 468):

  ```sql
  SELECT instrument_id
    FROM "position"
   WHERE instrument_id ~* '(USDT|USDC|BUSD|FDUSD|TUSD)$';
  ```

  Returns 0 rows. The fenced code block is verbatim — copy-paste straight into `psql`.
- [ ] Document Phase 1 completion as CHANGELOG `[3.1.13]` entry
- [ ] **Re-enable** cold-archive + hot-tier-trim crons (un-pause from pre-deploy step)
- [ ] Run forward-mode cold-archive manually once to verify NT-core canonical tables now archive (or correctly skip; depends on data age)

### Rollback (any soak failure)

- [ ] Per runbook §"Rollback procedure" — `docker compose stop nt-v3-ns4dca-ctl`, `git revert <Phase 1 commit>` in both repos, `docker compose up -d nt-v3-ns4dca-ctl`
- [ ] Verify `live_trades` count restored to pre-deploy snapshot
- [ ] NT-core canonical tables remain on disk (not dropped); empty until next Phase 1 attempt
- [ ] Re-enable paused crons (cold-archive + trim) regardless of rollback or success
- [ ] File a rollback investigation note in `docs/SESSION_STATE.md` or memory; capture root cause before next Phase 1 attempt

---

## Phase 1 → Phase 2 graduation checklist (deferred until Phase 1 proven)

### Phase 2 prerequisites that MUST land before extending CachePostgresAdapter to s1-vd / s1-vd-v12-bidir / at-v11-ho

- [ ] **R-5 mitigation chosen + implemented**: pick (a) port bridge log-truth filter into NT-core as out-of-tree patch 05; OR (b) per-strategy startup pre-check that filters venue position reports against the strategy's own scope; OR (c) move perp strategies to a separate Binance demo sub-account
- [ ] **R-3 lint check added**: `validate-storage-predicates.sh` extended to fail any strategy config that sets `generate_missing_orders=False` (zombie-row failure mode)
- [ ] **B-4 Tier 3 decision pinned**: Phase 4 will cut bridge reads to NT-core; if Tier 3 retry isn't applied by then, drift becomes user-visible. Decide BEFORE Phase 4: (a) build retry-with-backoff in Rust; (b) build periodic anti-drift sweep in Python; (c) accept Q1-style operator-monitored drift detection
- [ ] **F-3 Ed25519 signing fix shipped** for AT-V11 (independent issue but needed before AT-V11 onboards Phase 2)

### Phase 2 deploy checklist (per strategy)

For each of `s1-vd`, `s1-vd-v12-bidir`, `at-v11-ho` (sequential, not parallel; each gets its own 24 h soak):

- [ ] Run the Phase 1 deploy checklist as a TEMPLATE
- [ ] R-5 mitigation verified active for THIS strategy (cross-strategy phantom defense)
- [ ] Pre-deploy snapshot of THIS strategy's `live_trades` open rows
- [ ] 24 h soak with same Q1/Q2/Q3 acceptance criteria
- [ ] No regression of OTHER strategies' parity during the soak (perp strategies share account; check at-v11-ho `"position"` doesn't change while soaking s1-vd)

---

## Reading order for picking this up cold

1. This file (Phase 1 runbook)
2. `nautilus_core/PATCHES.md` (3 active patches, all compatible with Phase 1)
3. `docs/STORAGE_TIERING_PLAN.md` §4d (predicate table — must be updated atomically with Phase 1)
4. `docs/RECONCILIATION_ARCHITECTURE.md` §13 (log-truth principle — preserved through Phase 1)
5. `docs/sys_docs/BUILD_PROCESS.md` §WS-3 (high-level 6-phase plan)
6. The cmem (operator's local Claude memory) entry `project_nt_v3_canonical_persistence.md`
