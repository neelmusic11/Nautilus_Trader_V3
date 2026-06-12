# Plan 14 · S5 — Namespace the engine tables into `nautilus.*` (design + decision)

> **⛔ MOOTED by S6 (2026-06-12).** The 2026-06-12 ground-truth audit
> (`14f_DB_CANONICAL_PROJECTION_DELETION.md`, memory
> `project_canonical_projection_truth_2026_06_12.md`) established that the engine
> never writes PG (in-memory cache; the engine tables were a manual one-time
> projection load) and that the projection is non-critical observability. The
> operator chose **Option C — delete the projection** (S6). With the ~30 engine
> tables removed, there is nothing left to namespace → **S5 will not be built.**
> This file is retained as the investigation record; §2's "engine recreates its 30
> tables on boot" premise is also corrected as FALSE by that audit.

> DESIGN (non-destructive investigation, 2026-06-11). Like S3-cutover, S5 is
> fleet-coupled and validated only at the Re-Arm restart. Status SoT: `00_INDEX.md`.

## 1. What S5 is (and isn't)
Move the ~30 tables NautilusTrader's `PostgresCacheDatabase` creates (16 trading-cache
+ 14 dormant DeFi) out of `public` into a dedicated `nautilus` schema, so `public`
holds only OUR ~48 tables and ownership is structural.

**It is NOT resolving a name collision.** The engine tables are *singular*
(`order`, `strategy`, `instrument`, `position`, `trade`, `account`, `signal`,
`currency`, `bar`, `quote`, `order_event`, `account_event`, …); ours are
*plural/suffixed* (`order_events`, `strategies`, `instruments`, `live_trades`,
`position_snapshots`, `signal_events`, …). They coexist in `public` today without
any literal conflict. **S5's value is purely organizational clarity** ("simple
robust precise" — 30 engine tables out of `public`), NOT a correctness fix.

## 2. Mechanism (no Rust recompile)
- The engine DDL (`nautilus_core/schema/sql/tables.sql`) uses **unqualified** names
  (`CREATE TABLE IF NOT EXISTS "order"` …) → it creates/queries in whatever schema
  `search_path` resolves first.
- The engine connects via **libpq env vars** (`CacheConfig(DatabaseConfig(type=…))`,
  host/port left None — `NS/strategies/run.py:1026`). So `search_path` is injectable
  per-connection via **`PGOPTIONS=-c search_path=nautilus,public`** on the container.
- → Create an empty `nautilus` schema; set `PGOPTIONS` on the engine's container;
  the engine recreates its 30 tables in `nautilus.*` on boot. At Re-Arm the DB is
  wiped anyway, so the engine tables (pure cache, rebuilt from venue + events) just
  reappear in the new schema — **no data migration needed.**

## 3. BLAST RADIUS — 3 services, not just the engine (verified)
Two of OUR services reference engine tables by **unqualified** name and would break
if those tables move to `nautilus.*` without their connection also seeing it:
- **cdc-translator** (`services/cdc-translator/handlers/*.py`) — WRITES
  `INSERT INTO "order_event" / "account_event" / "instrument" / "position" /
  "trade" / "account" / "currency"` (it mirrors engine events into the engine tables).
- **health-monitor** (`ops/health-monitor/health_monitor.py:503`) — reads `FROM "position"`.
→ Both need the same `PGOPTIONS=-c search_path=nautilus,public` (or qualified SQL).
The nui_bridge_actor's own psycopg2 connection writes only OUR `public` tables, so it
is unaffected by a `nautilus,public` path (public stays resolvable; our tables exist
only in public).

## 4. FOOTGUN — search_path must be CONNECTION-scoped, never a global role default
If `search_path = nautilus, public` is set as a **role default**
(`ALTER ROLE … SET search_path`), then any UNQUALIFIED `CREATE TABLE` in OUR init
files would land in `nautilus` (first on path) once the schema exists — silently
moving our tables into the engine's namespace. **Mitigation:** scope the path via
`PGOPTIONS` on the *engine/cdc/health containers only*; leave the role default and
the initdb session at `public` so all 48 of our tables build in `public` as today.
The `test_initdb_replay` gate (runs initdb with no PGOPTIONS) is the guard that our
tables still land in `public`.

## 5. Staged artifacts (when S5 is built)
1. **init**: `CREATE SCHEMA IF NOT EXISTS nautilus;` + grants to the engine role
   (new `NN_nautilus_schema.sql` + rollback + ledger + count bump). Empty schema —
   the engine fills it. Our init files keep creating in `public` (no path change at
   initdb time → replay gate proves it).
2. **compose env**: `PGOPTIONS=-c search_path=nautilus,public` on the strategy/runner
   containers + `cdc-translator` + `health-monitor` (NOT on manager/relay/bridge-only
   paths unless they read engine tables — they don't).
3. **verify at Re-Arm restart**: engine boots → 30 tables appear under `nautilus.*`;
   `public` holds only our tables; cdc-translator inserts + health-monitor `FROM
   "position"` still resolve; a `\dt nautilus.*` / `\dt public.*` snapshot confirms
   the split.

## 6. Cost / benefit — and the open decision
- **Benefit:** organizational only — `public` shrinks from ~78 to ~48 (ours);
  engine ownership becomes structural; future readers stop conflating singular
  engine tables with our plural ones. No bug is fixed.
- **Cost / risk:** fleet-coupled env change across 3 service types; the
  connection-vs-role search_path footgun (§4); the engine is a vendored Rust dep, so
  any behavioural surprise (its embedded migrations, the cdc mirror, partitioned
  `block`/`token` DeFi tables) only surfaces at the Re-Arm restart. Validated nowhere
  until then.
- **Relation to other work:** strictly lower value than the **S3 cutover** (which
  removes 11 tables AND simplifies the write path) and orthogonal to it.

**RECOMMENDATION:** S5 is the lowest-value / highest-subtlety remaining Plan-14 item
(organizational only, no collision to fix, vendored-engine coupling). Options:
(a) **defer/skip** — leave engine tables in `public`; spend the Re-Arm budget on the
higher-value S3 cutover instead; (b) **build the additive half now** (the empty
`nautilus` schema init file + the documented PGOPTIONS plan) and flip it on at Re-Arm
only if desired. Either way, do NOT apply the PGOPTIONS change live (blackout/freeze).

## 7. Return to track
S5 does not block M5/Re-Arm. Resume pointer stays `00_INDEX.md`. If skipped, the 87→~30
goal is still substantially met by S2+S4 (dead tables gone) + S3 (events 11→1); the
engine's 30 simply stay in `public` rather than `nautilus`.
