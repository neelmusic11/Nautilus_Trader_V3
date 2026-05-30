# 01 — Accidental Complexity Inventory & Verdicts (2026-05-20)

**Auditor:** Accidental Complexity Auditor (read-only)
**Scope:** `/home/neelesh/NT-V3/` + `/home/neelesh/Nautilus_Strategies/`
**Inputs:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md`, all 16 `audit_2026_05_20/` scratch artifacts (Phase 0, 1, 3), `docs/sys_docs/ARCHITECTURE.md`, archived `docs/_archive/WS3_OPTION_E_PLAN.md`, `docs/sys_docs/BUILD_PROCESS.md`, `README.md`, `strategies/STRATEGY_ARCHITECTURE.md`, `strategies/GATE_REGISTRY.md`, 19 feedback memory files.

**Method:** Each catalogued complexity source is classified ACCIDENTAL / ESSENTIAL / ACCIDENTAL-BUT-SUNK using the strict definitions in the brief. Citations follow the audit's `file:line` + `AUD-###` convention.

**User question:** "where did we make extra unwanted or not useful changes?" — answered by the items tagged ACCIDENTAL below (Layers 1–4 + the two roll-up tables at §5).

---

## Layer 1 — NUI (control surface)

### L1-01 · `manager.py` 5,327 LoC / 118 routes / 144 functions monolith
**LoC / surface impact:** 5,327 LoC; 8 orthogonal product surfaces (auth, admin/ops, per-strategy reads, risk read-models, reports, container control, PG admin, system stats/SSE/dashboard) — `nui/manager/manager.py:1` head, AUD-002.
**Origin:** Grew incrementally through NT-AUDIT-P2-002 extractions (`auth.py`, `db.py`, `commands.py`, `upnl_stream.py`, `pg_endpoints.py`, `ui_assets.py`, `pg_trades.py` already exist) — the **helpers** were extracted but the **routes** were never moved (`11_nui_findings.md` N-C4).
**What it buys us:** A single FastAPI app object with all routes registered in lifespan order. Zero — every other extraction option (`APIRouter`) is supported by FastAPI natively; manager loses nothing functional by being split.
**What it costs us:** Every endpoint change re-reads 5,327 LoC; module-scope globals (`_sse_queues`, `_sse_metrics`, `_pg_conn`, `_redis_revoke`) shared across unrelated routes; review diff-volume amplified; `manager.py` carries **17 ImportError-suppression sites** alone (AUD-048).
**Could a simpler thing work?** Yes — `nui/manager/routes/{auth,admin_docker,admin_pg,strategies,risk,reports,dashboard}.py` each mounted via `app.include_router()`. Concrete line ranges already mapped at AUD-002 fix block.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** The fix is a mechanical move (118 decorators, 6-8 sibling files), the sibling extraction pattern is already established (7 prior extractions worked), and zero behaviour changes. The monolith provides no compensating benefit — sibling helpers prove FastAPI tolerates the split fine. Failure modes (shared module-scope globals, drift between handlers) are the textbook symptom of accidental complexity.
**If accidental, what would replace it?** Six `APIRouter` files at ~400 LoC each + `manager.py` ≤ 800 LoC of lifespan/SSE/wiring only.
**Risk of leaving it:** **MEDIUM** — AUD-002 CRITICAL severity is structural-debt, not firing-now; but every future fix lands here.

### L1-02 · `ui_assets.py` 6,727 LoC inlined HTML/JS (V2 rollback 6,290 LoC + V3 ~430 LoC)
**LoC / surface impact:** 6,727 LoC; 93% of the file is the legacy V2 dashboard kept behind `/v2` (`manager.py:2852-2857`); 4.3 MB of vendored Babel/React (`static/vendor/`) only consumed by V2 — AUD-003, N-H3, N-M1.
**Origin:** V3 cutover (frontend rewrite to JSX + Vite bundle in `static/v3/dist/v3_app.js`) — V2 left in place as "rollback" with no expiry policy or sunset doc.
**What it buys us:** A one-click rollback if V3 has a catastrophic bug. Hypothetical — V3 has been live since 2026-04-25 (per CHANGELOG) without ever needing V2 fallback.
**What it costs us:** 6,290 LoC of dead inline HTML+CSS+JS in every diff/IDE/grep; 4.3 MB vendored babel.min.js shipped in every manager image; `react.development.js` (unminified) leaks React error messages.
**Could a simpler thing work?** Yes — git tag at `[3.1.0]` SHA. If rollback needed, `git checkout <SHA> -- ui_assets.py`. Strictly safer than carrying dead code that **no one is maintaining**.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** A "rollback" path that has never been used in 4+ weeks of production carries 93% of the file. Git is the rollback mechanism. The 4.3 MB of vendored JS is consumed only by V2 (V3 uses `static/v3/dist/*.js` built in stage-1 Docker). Deleting V2 + vendor/ shrinks the manager image and shrinks the largest file in the repo by 6,300 LoC for zero functional loss.
**If accidental, what would replace it?** Delete `_get_dashboard_html_v2()`, delete `/v2` route, delete `static/vendor/`, add CHANGELOG entry citing the git SHA.
**Risk of leaving it:** **LOW** — pure dead code; bites only via cognitive load.

### L1-03 · 9 docker-passthrough endpoints (verified count: 5)
**LoC / surface impact:** 5 docker-REST passthrough endpoints (`/api/v1/admin/containers`, `/container-logs`, `/container/{n}/restart`, `/container/{n}/stop`, `/admin/logs/archive`) + 34 strategy-side `/api/v1/admin/*` references in v3 JSX (`manager.py:4151-4509`; AUD-008 partially-verified).
**Origin:** Early NUI design when the operator UI was a literal Docker console; `bot_handler.py` Telegram surface also took raw container names (`/restart <name>`, `/stop <name>`).
**What it buys us:** Operators get container restart/stop/log directly through the dashboard without SSH.
**What it costs us:** Couples NUI wire format to Docker — `list_containers` returns `docker_host` and `compose_project` literally in the JSON; **non-Docker deployment (k8s/systemd/bare-metal) requires an entirely new UI contract**. Telegram operators must memorize container names like `nt-v3-s11-spot-bidir`.
**Could a simpler thing work?** Yes — `/strategies/{sid}/lifecycle` with verbs `restart`, `pause`, `resume`, `logs?lines=N`. Manager translates `sid → container_name → docker proxy` internally.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** The container-name leak is unambiguously an abstraction failure (the bot_handler header literally says "Institutional-grade UX redesign: business-level display names" then ships `/restart <container-name>`). The strategy-keyed abstraction is straightforwardly implementable. The product requirement is "restart strategy X", not "restart container nt-v3-s11".
**If accidental, what would replace it?** Strategy-keyed lifecycle endpoint + StrategyNameResolver mapping; remove `docker_host`/`compose_project` from response bodies.
**Risk of leaving it:** **MEDIUM** — pins the platform to Docker forever; operator UX regressions every time a container is renamed.

### L1-04 · Two parallel command sockets (PG LISTEN + SDK PG-polling)
**LoC / surface impact:** ~60 LoC of dead bridge handler + doc claims (`nui_bridge_actor.py:1042-1156`); `client.py:2161-2254` PG poller; SDK polled SQLite **before AL-P2-CTRL-001 cutover** but now polls PG (AUD-007).
**Origin:** WS-3 Option E plan §3 declared NUIBridgeActor as "the only external command socket"; in parallel the SDK kept its own command-poll path; `force_exit` was wired through SDK only while LISTEN became ACK-only.
**What it buys us:** **Nothing of value today.** `pg_notify('force_exit')` has **zero producers in code** (grep), and the LISTEN consumer is ACK-only — it's pure scaffolding (`24_adversarial_verification.md`, AUD-007).
**What it costs us:** Operator + auditor confusion (`WS3_OPTION_E_PLAN.md §3` and `ARCHITECTURE.md §3.2` describe a `pg_notify("manager_command")` path that **does not exist**); ~60 LoC of dead handler; every new audit must rediscover the dead branch.
**Could a simpler thing work?** Yes — pick one socket. SDK PG-polling is the live path; LISTEN `force_exit` is dead. Delete the dead branch and update the docs.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** A "second socket" that has no producer and an ACK-only consumer is not a redundancy — it's vestigial code. Worse, the docs lie about it (D-6 in `AUDIT_..._VERIFIED.md:90` confirms `_on_manager_command` flow has zero source matches). The non-existence in code is dispositive.
**If accidental, what would replace it?** Delete LISTEN `force_exit` branch + the doc claim. SDK PG-polling becomes the single canonical command socket.
**Risk of leaving it:** **HIGH** — high developer-confusion cost; auditors keep landing on the wrong path; new contributors will wire fixes to the dead branch.

### L1-05 · 17 ImportError-suppression sites in `manager.py` alone
**LoC / surface impact:** 17 dual-tier ImportError blocks (`manager.py:107-194` + the dual `.foo / foo` pattern, AUD-048). Aggregate across platform: 76 silent `except ImportError` (excluding `nautilus_core/`, `__pycache__/`, `/tests/`).
**Origin:** Manager runs both as a module (`from .auth import ...`) and as a script (`from auth import ...`) depending on container vs dev; the dual-tier was added to tolerate both. Then the pattern multiplied as a copy-paste.
**What it buys us:** Local development without `pip install -e`. Marginal benefit — `python -m nui.manager.manager` already works.
**What it costs us:** Silent fallbacks mask **real** broken imports (cf. AUD-001 — both `strategies.shared.symbol_normalization` and `strategy_actor.shared.symbol_normalization` import attempts fail at runtime in the manager container, but the local `_fallback_normalize_logical_symbol` silently takes over).
**Could a simpler thing work?** Yes — one canonical import shape per service (`from .auth import …`); enforce via lint rule; if the import fails, fail loudly at boot.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** The dual-tier "works under both layouts" requirement was solved by Python's `-m` flag a decade ago. The cost (silent fallback hiding production import failures) is exactly the kind of footgun the audit's feedback memory `feedback_long_term_fixes.md` warns against.
**If accidental, what would replace it?** Single-tier relative imports + `python -m` execution + a lint rule banning `except ImportError` in non-test code.
**Risk of leaving it:** **MEDIUM** — every silent fallback is a potential AUD-001-class incident.

### L1-06 · Manager-as-PG-writer (refuted "manager never writes" doc claim)
**LoC / surface impact:** 3 manager UPDATE/DELETE sites on `live_trades` (`manager.py:1649`, `:5271`, `:5308`), plus writes to `metadata`, `nui_commands`, `pair_locks`, `order_events.dismissed_at`, `nui_audit_log`, `strategies`, `notification_events`, `nui_strategy_events`, `audit_log` (AUD-019, D-N1).
**Origin:** Operator endpoints (force-close, orphan-purge, audit, capability flags) needed PG writes; written inline rather than queued through the bridge.
**What it buys us:** Single round-trip on operator clicks (no async wait for bridge to dequeue). Real but small.
**What it costs us:** Violates `ARCHITECTURE.md:550` "manager never writes" claim — auditors trust the doc, find the writes by grep, lose trust. Creates a 4th writer on `live_trades` (bridge + SDK + manager + pg_healer) with **different ON CONFLICT semantics**. Each schema migration must touch the manager writers too.
**Could a simpler thing work?** Yes — operator endpoints write a `nui_commands` row, the bridge dequeues and mutates `live_trades`. The `force_exit` path already works that way (`manager.py:2275` queues, bridge dequeues).
**Verdict:** **ACCIDENTAL**
**Why this verdict:** The doc said "single writer" and the architecture decided that, but the implementation cheated for latency. Two paths to fix: (a) make the doc match (acknowledge multi-writer + accept the cost of the partial-unique-index race guard), or (b) make the code match the doc (queue all writes). Either way the current state is mid-refactor accidental.
**If accidental, what would replace it?** Move 3 manager writes behind `nui_commands` → bridge consumer (matches the existing `force_exit` pattern).
**Risk of leaving it:** **HIGH** — every schema change touches 4 writers; AUD-019 CRITICAL.

### L1-07 · Independent telegram-relay YAML re-parse
**LoC / surface impact:** `queries.py:547-575` `_load_strategy_yaml` + `_flatten_strategy_yaml_config` (~120 LoC); plus `_strategy_capability_enabled` duplicated across SQLite (`commands.py:231-249`) and PG (`queries.py:451-472`); AUD-009 + N-M3.
**Origin:** Telegram-relay was originally a separate process with no manager dependency; it re-read YAMLs to answer `/strategy_config`.
**What it buys us:** Theoretically — relay continues working if manager is down. In practice the relay needs the manager + PG anyway (for SDK heartbeat, command queuing).
**What it costs us:** 7th strategy-metadata source. `CONFIG_DIR=/app/configs` is **not mounted** in production (live `docker inspect` confirms) → `_load_strategy_yaml` returns `{}` silently for 9 of 10 strategies (AUD-009 FIRING NOW). Operator-facing Telegram replies are blank/wrong.
**Could a simpler thing work?** Yes — relay reads PG `metadata` (the SDK already writes it). Single source of truth.
**Verdict:** **ACCIDENTAL** (also currently broken — AUD-009 firing now).
**Why this verdict:** The independence rationale was speculative; the actual deploy has the relay co-located with manager + PG; the YAML reader is dead code that returns empty. A real production failure (operator-visible) is occurring **right now** because of this complexity.
**If accidental, what would replace it?** Delete `_load_strategy_yaml` + `_flatten_strategy_yaml_config`. Have relay query the PG `metadata` view the manager already populates.
**Risk of leaving it:** **HIGH** — manifesting now.

### L1-08 · `ARCHITECTURE.md §3.2` documenting a `pg_notify("manager_command")` path that doesn't exist
**LoC / surface impact:** ~25 LoC of stale doc + 1 ASCII diagram (`docs/sys_docs/ARCHITECTURE.md:220-245`, AUDIT_..._VERIFIED.md D-6).
**Origin:** Original WS-3 Option E aspirational plan; the implementation never matched the spec; doc not updated.
**What it buys us:** Nothing.
**What it costs us:** Every new auditor + AI assistant trusts the diagram, then loses trust when grep confirms `_on_manager_command` has zero source matches.
**Could a simpler thing work?** Delete the stale section; replace with the actual flow (SDK PG-polling).
**Verdict:** **ACCIDENTAL**
**Why this verdict:** Doc rot is the simplest possible accidental complexity. Cost-of-keeping is 100% drift; cost-of-fixing is one PR.
**If accidental, what would replace it?** Rewrite §3.2 to reflect the SDK PG-poller path actually in use.
**Risk of leaving it:** **MEDIUM** — feeds every misdirected audit and every "where is this implemented?" question.

### L1-09 · 7 sibling helper extractions that pulled out helpers but not routes
**LoC / surface impact:** `auth.py` (199), `db.py` (441), `commands.py` (249), `upnl_stream.py` (445), `pg_endpoints.py` (520), `ui_assets.py` (6,727), `pg_trades.py` (901), `notifications.py` (344) — extracted, BUT 118 routes still in `manager.py`.
**Origin:** Phase-0 seed claim "manager doesn't even reuse its sibling helpers" — this is **refuted** (the imports exist at `manager.py:107-194`). The extractions worked; the route-level extraction was never done.
**What it buys us:** Helpers are independently testable + reusable. Real benefit captured.
**What it costs us:** Half-done refactor: helper layer extracted, route layer not. So the imports look clean but the routes live in the monolith. See L1-01.
**Could a simpler thing work?** Yes — complete the extraction (move routes to `routes/*.py`).
**Verdict:** **ACCIDENTAL-BUT-SUNK** (the extractions themselves are good; the unfinished route-level work is accidental).
**Why this verdict:** The siblings are net-positive — they did partition concerns (auth, db, commands, upnl_stream are each independently auditable). The unfinished work is what stings. Sunk cost is in the test surface that assumes `manager.py` is the surface for routes.
**If accidental, what would replace it?** Complete the extraction (see L1-01).
**Risk of leaving it:** LOW for the helpers themselves; subsumed by L1-01 for the routes.

---

## Layer 2 — DB (persistence)

### L2-01 · 22+ PG DSN resolver functions with 3 different chains
**LoC / surface impact:** ≥22 distinct resolver implementations across NT-V3 + Strategies (`10_db_findings.md` D-N4; AUD-025 verified ≥22, audit originally claimed 13). Resolvers spread across `nui/manager/db.py`, `nui/manager/upnl_stream.py`, `nui/manager/pg_endpoints.py`, `nui/manager/pg_trades.py`, `nui/sdk/pg_healer.py`, `nui/sdk/pg_trade_writer.py`, `ops/telegram-relay/queries.py`, `ops/telegram-relay/commands_writer.py`, `ops/telegram-relay/pg_live_trades.py`, `ops/health-monitor/health_monitor.py`, `strategies/shared/universe_discovery.py`, `strategies/shared/circuit_breaker.py`, and per-strategy local `_read_pg_dsn()` in S1/S6/S7/S11.
**Origin:** Copy-paste between services. Each service author needed PG access and wrote their own resolver chain because no canonical existed early on.
**What it buys us:** Each service is self-contained (no shared-lib dependency).
**What it costs us:** **Three different resolution chains** (secret-first vs env-first vs file-only); silent empty-DSN returns crash strategies on local socket fallback; **2026-05-18 S3 restart-loop incident** caused by exactly this (`feedback_pg_dsn_resolution.md`). Adding a new secret requires touching 22+ sites.
**Could a simpler thing work?** Yes — one canonical `read_pg_dsn(kind: Literal["strategy","trading_ops","marketdata"])` (already half-done in `strategies/shared/universe_discovery.py:31-53`); all other sites import it; raise loudly on empty.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** Three different resolution chains is dispositive. One incident already caused (feedback file). The canonical resolver already exists in the audit's recommended location. The 21 other copies are pure copy-paste accidental complexity.
**If accidental, what would replace it?** One `resolve_dsn()` helper, raise on empty, 21 callers `from … import resolve_dsn`. Delete the locals.
**Risk of leaving it:** **HIGH** — incident already fired; will fire again on any new secret rotation.

### L2-02 · 4-writer fan-in on `live_trades` (bridge + SDK + manager + pg_healer)
**LoC / surface impact:** 57 mutation statements on `live_trades` across 4 OS processes (`10_db_findings.md` D-N1, AUD-019). Three writers also disagree on ON CONFLICT semantics (DO NOTHING vs DO UPDATE).
**Origin:** Historical: SDK wrote first (PgTradeWriter), bridge added later (cache projection), manager added for operator endpoints, pg_healer added at boot. Each was a localized fix to a real problem.
**What it buys us:** Each writer has low latency on its own path. PgTradeWriter writes on every fill; bridge projects cache state every cycle; manager mutates on operator click; pg_healer cleans up orphans at boot.
**What it costs us:** Schema migrations touch ≥4 writers with hand-coded column lists (AUD-022 — 50-col table, columns added but not all writers populate `_num` cols). Two of the writers race on the same row (AUD-024 — bridge INSERT without ON CONFLICT vs SDK ON CONFLICT DO NOTHING). Migration 36 partial unique index is now in place (AUD-020 refuted) so the race rolls back rather than double-writing, but the architecture is still wrong.
**Could a simpler thing work?** Yes — bridge as single writer; SDK + manager + pg_healer queue into `nui_commands` and bridge dequeues (matches existing `force_exit` pattern).
**Verdict:** **ACCIDENTAL-BUT-SUNK**
**Why this verdict:** The unification is the right end-state but expensive: PgTradeWriter is the hot path (every fill); demoting it to a queue introduces latency. The audit (D-N1 fix) acknowledges effort=L. Migration 36 makes the current state tolerable. Worth doing but not urgent.
**If accidental, what would replace it?** Bridge becomes sole writer; PgTradeWriter retires; manager queues to `nui_commands`.
**Risk of leaving it:** **MEDIUM** — race window closed by index, schema-drift still real.

### L2-03 · 12-writer fan-in on `metadata` (12 writers, 6 modules)
**LoC / surface impact:** 12 INSERT sites in 6 modules (`10_db_findings.md` D-N3, AUD-029). Asymmetric seed: AT-V11=7 config rows, every other strategy=1 (AUD-050 FIRING NOW).
**Origin:** `metadata` was designed as a free-form KV bag; every component that needed strategy-scoped state wrote to it; no schema discipline.
**What it buys us:** No schema migration needed when a new key emerges. KV bags are easy in the small.
**What it costs us:** Schema-by-grep maintenance (`grep "key='foo'"` across 6 modules to find consumers). Typos silently insert new rows. Cross-strategy `__system__` collides with strategy-scoped semantics. AT-V11's 7/1 row asymmetry is currently producing operator-visible bugs (AUD-050).
**Could a simpler thing work?** Yes — promote each common key to a typed column on a typed table (`risk_state.halted` is the exemplar already in place).
**Verdict:** **ACCIDENTAL**
**Why this verdict:** The KV-bag is the canonical anti-pattern at scale. The asymmetric seed (1 strategy has 7 rows, 9 have 1) is direct evidence the bag has no enforced schema. Each writer's column-set drift is the textbook failure mode.
**If accidental, what would replace it?** Per-feature typed tables (cf. `risk_state`); mark `metadata` deprecated; new code disallowed from writing to it.
**Risk of leaving it:** **MEDIUM** — AUD-050 manifesting now; structural debt grows with each new strategy.

### L2-04 · 33 init SQL scripts run via `ON_ERROR_STOP=0` (silent migration failures)
**LoC / surface impact:** 33 forward init scripts + 32 rollback (`init-db.sh:30-33`, AUD-023 verified). All failures silently swallowed via `|| { echo "warning…"; }`.
**Origin:** Early bootstrap script wanted re-runnable behaviour (so `init-db.sh` could be re-applied on existing volumes). `ON_ERROR_STOP=0` was the easy way to tolerate `IF NOT EXISTS` re-runs.
**What it buys us:** Re-runnable bootstrap. Real but achievable with a proper migration tool.
**What it costs us:** Schema state non-deterministic. A typo'd ALTER, a missing-column reference, a permissions error — all invisible. `dba_migration_log` tracks WS-2 cutover checkpoints only, NOT per-file applies. The 2026-05-16 NEW-1 migration was blocked 4h by idle-in-tx sessions and the script couldn't tell (`feedback_pg_drain_check_before_ddl.md`).
**Could a simpler thing work?** Yes — Alembic or sqitch (any migration tool with an applied-versions ledger); or at minimum `ON_ERROR_STOP=1` + a `schema_migrations(filename, applied_ts, checksum)` table + bubble errors.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** "Silent migration failure" is exactly the production-corruption class the system claims to defend against. The fix is a well-known pattern (every other ops shop uses Alembic). The current "swallow + warn" is a footgun for which no real benefit exists.
**If accidental, what would replace it?** Alembic + per-file ledger + hard-stop on error.
**Risk of leaving it:** **HIGH** — invisible schema corruption is the worst failure class.

### L2-05 · No applied-versions ledger
**LoC / surface impact:** Coupled with L2-04. `dba_migration_log` is C0..C8 cutover-only, not per-file (AUD-023).
**Origin:** Same as L2-04.
**What it buys us:** Nothing.
**What it costs us:** No deterministic answer to "did `36_live_trades_unique_open.sql` apply on this deploy?" — operator must SELECT to verify (AUD-020 was originally Critical until a manual verification refuted it).
**Could a simpler thing work?** `schema_migrations(filename PK, applied_ts TIMESTAMPTZ, checksum)`. One table.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** Closely coupled to L2-04. Trivial to fix.
**If accidental, what would replace it?** Add `postgres/init/00a_schema_migrations.sql` + wrap each init in `INSERT … ON CONFLICT DO NOTHING` into the ledger.
**Risk of leaving it:** **MEDIUM** — couples with L2-04 to make schema state non-verifiable.

### L2-06 · 39 `conn.commit()` calls across the platform
**LoC / surface impact:** 39 raw commits (AUD-027). Bridge has 5 sites guarded by `if hasattr(self._pg_conn, "commit")` — conditional rollback on autocommit connections never fires.
**Origin:** Each writer wrote its own transaction-boundary policy. No platform-wide "WS-2 cycle = one transaction" contract.
**What it buys us:** Localized transaction control per call site.
**What it costs us:** Mid-cycle exceptions can leave `live_trades` half-projected (dedupe done, projection rolled back). The `hasattr` probes are evidence the writer doesn't know whether its connection is autocommit.
**Could a simpler thing work?** Yes — `with conn:` per cycle (psycopg2 connection-as-context-manager = BEGIN/COMMIT/ROLLBACK). Drop hasattr probes; standardize on non-autocommit for writes.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** The pattern proves the abstraction has no platform-wide contract. The `hasattr` probes are smell incarnate.
**If accidental, what would replace it?** Single transaction per bridge cycle; document in ARCHITECTURE.md §4.1.
**Risk of leaving it:** **MEDIUM** — partial-state failure class.

### L2-07 · Two `nui_bridge_actor.py` copies (5,621 vs 5,622 lines, md5 differ)
**LoC / surface impact:** 5,622 LoC orphan in `NT-V3/strategy_actor/shared/`; 5,621 LoC live in `Nautilus_Strategies/strategies/shared/` (bind-mounted into containers). AUD-001, AUD-004.
**Origin:** Original design had the bridge in the NT-V3 platform repo; strategies were rsync'd to deploy. The bind-mount model later inverted the source-of-truth, but the NT-V3 copy was never deleted.
**What it buys us:** Nothing — only the live copy runs in containers.
**What it costs us:** Every audit, refactor, AI assistant must distinguish 5,622 LoC of dead code from the live copy. IDE "go-to-definition" can land in the wrong tree. Drift = audit cite line numbers point at orphan (AUD-019: cited `:2134` → actual `:2157`).
**Could a simpler thing work?** Yes — delete the orphan. One PR (AUD-001 + AUD-NEW-A).
**Verdict:** **ACCIDENTAL**
**Why this verdict:** Dispositive — only one file runs, the other is stale. 11,330 LoC removable.
**If accidental, what would replace it?** Delete `/home/neelesh/NT-V3/strategy_actor/`. Update 4 docs (ARCHITECTURE.md:141-145, STRATEGY_DEPLOYMENT.md:58/92, SDK_INTEGRATION.md:658) in the same PR.
**Risk of leaving it:** **HIGH** — biggest pure dead-code mass in the system; every grep hits it.

### L2-08 · `live_trades` 50 columns, schema vs ORM vs seed drift potential
**LoC / surface impact:** 50 columns added across 6 migrations (init/11, 13, 16, 19, 22, 25, 26 — AUD-022 verified). Writer column-lists drift: SDK INSERT at `:235` omits `entry_price_num`/`qty_num` that init/19 added.
**Origin:** Bolt-on migrations as features landed (precision NUMERIC cols, venue order IDs, reconciliation log, entry/exit ts_ns).
**What it buys us:** Each migration was a small, reviewable change.
**What it costs us:** Adding a new column touches ≥4 writers × ≥12 SQL strings. Init/19's stated intent ("switch reads to NUMERIC after validation") has not landed — SDK still writes DOUBLE, so reads can't switch.
**Could a simpler thing work?** Yes — centralize the column manifest as a Python dataclass with a single `columns()`/`values()` builder used by every writer. Or SQLAlchemy Core (not ORM) for the table only.
**Verdict:** **ACCIDENTAL-BUT-SUNK**
**Why this verdict:** Each migration was justified at the time; the cumulative drift is now real. Fix requires touching the hot path (PgTradeWriter), which carries deploy risk. Worth doing alongside L2-02 (single-writer unification).
**If accidental, what would replace it?** Centralized column manifest in `nui/sdk/live_trades_schema.py` consumed by all writers.
**Risk of leaving it:** **MEDIUM** — column drift visible per-row depending on last writer.

### L2-09 · The `nui_commands` queue + the `pg_notify` channel duplication
**LoC / surface impact:** `nui_commands` table is the live command queue; `pg_notify('force_exit')` LISTEN handler is dead (zero producers). 3 INSERT sites for `nui_commands` (manager + telegram + manager again), no UNIQUE / `op_id` (AUD-049).
**Origin:** Two designs coexisted during WS-3 evolution; the LISTEN side was never deleted.
**What it buys us:** `nui_commands` queue is essential (the live command socket).
**What it costs us:** Duplicate writers can queue the same command twice (no idempotency key). Coexistence with the dead LISTEN handler creates the "2 sockets" doc-vs-code mismatch (L1-04).
**Could a simpler thing work?** Yes — add `op_id TEXT UNIQUE WHERE status IN ('pending','processing')` to `nui_commands`; both writers compute the key.
**Verdict:** **ACCIDENTAL** (the duplication + missing idempotency key); the queue itself is ESSENTIAL.
**Why this verdict:** The queue is product-required (one canonical command socket — see L1-04 fix). The lack of idempotency + the dead LISTEN side are residual accidental complexity.
**If accidental, what would replace it?** UNIQUE constraint on op_id; delete LISTEN handler.
**Risk of leaving it:** **MEDIUM** — operator double-click → duplicate close-position.

### L2-10 · Per-strategy `config_*` metadata seed (1 row for 9 strategies, 7 rows for AT-V11)
**LoC / surface impact:** Live PG verification (AUD-050): AT-V11=7 rows (account, dry_run, initial_equity, max_long_trades, max_short_trades, timeframe, venue); every other strategy=1 row.
**Origin:** AT-V11 was the first strategy that wired its config publication to PG; other strategies were never retrofitted.
**What it buys us:** Nothing intentional. Pure inconsistency.
**What it costs us:** Telegram `/strategy_config` returns 1-row sparse for 9 strategies, 7-row full for AT-V11. Operator confusion (manifesting now per AUD-050).
**Could a simpler thing work?** Standardize all strategies to publish the same key set, OR delete the metadata-config path and document where config lives (YAML+dataclass).
**Verdict:** **ACCIDENTAL**
**Why this verdict:** An invisible inter-strategy divergence with no documented contract.
**If accidental, what would replace it?** Either retrofit all strategies to publish the same 7 keys, or delete the path.
**Risk of leaving it:** **LOW** — cosmetic but operator-visible.

---

## Layer 3 — Strategy Wiring

### L3-01 · 5 places hold strategy_id (env / YAML / dataclass / PG seed / runtime UPSERT)
**LoC / surface impact:** 5 sources must agree per strategy across 10 live strategies (AUD-040 verified). Live PG matches all 5 today but 0 tests enforce it.
**Origin:** Each artifact (compose, YAML, code, PG) needed an ID for its own purpose; no central registry exists.
**What it buys us:** Each artifact is independently meaningful.
**What it costs us:** Manual convention; the first copy-paste error will write a divergent PG row that the manager will believe (AUD-040). The user complaint "too many places to touch" lives here.
**Could a simpler thing work?** Yes — derive `nui_strategy_id` only from `NAUTILUS_UI_STRATEGY_ID` env (set once in overlay); drop YAML key + dataclass default (W-6). Reduces 5 → 2 sources.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** The 5-way agreement adds zero functional capability — strategy_id is one logical thing. The audit's W-8 fix (a 5-line CI test) is the smallest hard fix in the entire audit.
**If accidental, what would replace it?** One env-var canonical, collapsed via `_build_strategy_config_dict` runtime overlay. Plus a CI test asserting agreement.
**Risk of leaving it:** **HIGH** — copy-paste hazard on every strategy add.

### L3-02 · YAML + dataclass per-strategy params double-declaration
**LoC / surface impact:** S2 dataclass 36 fields, YAML 25 keys, runner reassigns 7 more via `nui_*` (AUD-039). 11 of 36 fields silently live on dataclass defaults. Pattern repeats across 8 strategies.
**Origin:** msgspec.Struct + YAML overlay was an early pattern; YAML was meant to override defaults, but no enforcement of "which file owns this field?"
**What it buys us:** YAML can be edited without Python edits.
**What it costs us:** Two parallel sources of truth with no equivalence check. Combined with L3-04 silent unknown-key drop, a misspelled YAML key reverts to dataclass default silently.
**Could a simpler thing work?** Yes — generate YAML from dataclass via `python -m strategies.shared.dump_defaults`. Operator copies + edits values. One source of truth.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** Two declarations of the same fact with no validator is the canonical case. Generator-pattern eliminates it.
**If accidental, what would replace it?** Dataclass-as-source; YAML auto-derived; CI test asserts `set(yaml_keys) ⊆ set(dataclass_fields)`.
**Risk of leaving it:** **HIGH** — combined with L3-04 produces the silent-misconfig class.

### L3-03 · 4-tier silent fallback chains (e.g. `manager.py:91-100`)
**LoC / surface impact:** ~10 lines per fallback; AUD-001 cited site (symbol normalization) confirms **both** tiers fail at runtime in the manager container and the local `_fallback_*` runs silently.
**Origin:** Defensive coding during NT-V3 v1→v3 evolution; each fallback was a "just in case the import moves" hedge.
**What it buys us:** Boot tolerance to import moves. Real but small.
**What it costs us:** Hides production-broken imports as silent fallbacks. Drift between fallback and canonical (e.g. fallback's `futures_map` is missing `1000WHY`/`1000X` added 2026-05-17).
**Could a simpler thing work?** Yes — one canonical import; loud failure if it can't resolve.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** Same root cause as L1-05 (silent ImportError). Defensive coding masking production failures is a textbook anti-pattern.
**If accidental, what would replace it?** Single import + loud fail.
**Risk of leaving it:** **MEDIUM** — drift accumulates silently.

### L3-04 · `NautilusConfig` lacking `forbid_unknown_fields=True`
**LoC / surface impact:** Zero subclasses across both repos set `forbid_unknown_fields=True` (`nautilus_core/nautilus_trader/common/config.py:195` base + every strategy Config subclass) — AUD-035 CRITICAL.
**Origin:** Inherited default from msgspec.Struct. Acknowledged by `GATE_REGISTRY.md:14-15` but never fixed.
**What it buys us:** Nothing positive.
**What it costs us:** **The single highest-leverage fix in the entire audit.** Every YAML typo (e.g. `g1_enable: true` vs `g1_enabled: true`) silently parses and the dataclass default takes over. No warning. The whole 17-gate registry pretends to be uniform because the runner cannot tell when a gate goes missing.
**Could a simpler thing work?** Add `forbid_unknown_fields=True` to NautilusConfig OR (if NT-core upgrade-safe) compute unknown-keys delta in `run.py:634` and raise.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** One-line fix per Config subclass (8 strategies). Eliminates the single largest silent-failure mode in the system. No counter-argument exists.
**If accidental, what would replace it?** `class FooConfig(NautilusConfig, ..., forbid_unknown_fields=True)`.
**Risk of leaving it:** **CRITICAL** (AUD-035 SEV).

### L3-05 · 5 Binance credential sources
**LoC / surface impact:** `.env BINANCE_MODE`, `docker-compose.yml` secret declarations, per-overlay `secrets:` block, `environment_loader.SECRETS`+`LEGACY_SECRETS`+`ENV_VARS`+`DEFAULTS` dicts, `strategies/run.py:956-981` `_read_secret`, parallel `strategies/shared/signing.py` (per signing-unification plan).
**Origin:** Binance credential rotation incident 2026-05-04 surfaced two parallel signing paths failing independently (`project_nt_v3_signing_unification.md`).
**What it buys us:** Defense-in-depth — if one path is broken, another might work.
**What it costs us:** Two parallel signing paths fail independently and produce confusing errors. Already triggered one rotation incident. `LEGACY_SECRETS` shim exists precisely because a prior migration drifted between sources.
**Could a simpler thing work?** Yes — retire `strategies/shared/signing.py`; route all Binance HTTP through NT-core's `BinanceHttpClient` (per the in-flight `SIGNING_UNIFICATION_PLAN.md`).
**Verdict:** **ACCIDENTAL-BUT-SUNK**
**Why this verdict:** The unification is in progress (`[3.1.17]` scheduled 2026-05-12+). Cost-of-removing is real (~1.5d for Stages 1-3). The 5-source state is incident-driven accidental; the path forward exists.
**If accidental, what would replace it?** Single `BinanceHttpClient` singleton (in-flight per `SIGNING_UNIFICATION_PLAN.md`).
**Risk of leaving it:** **MEDIUM** — incident already fired once.

### L3-06 · 5 universe inputs unioned at runtime
**LoC / surface impact:** `_build_reconciliation_instrument_ids` at `run.py:593-619` unions YAML `strategy.universe`, `symbol_map`, PG-discovered `candles_*`, market_cap/RC1 filter PG reads, `live_trades` ownership-claim PG reads.
**Origin:** Dynamic universe plan + symbol-map override + reconciliation needed historical positions; each feature added one input.
**What it buys us:** Strategies can use both explicit + PG-discovered + symbol-mapped + reconciled universes.
**What it costs us:** Five distinct sources collapse into one runtime set. Tracing "why is symbol X in S2's universe?" requires understanding all 5 inputs.
**Could a simpler thing work?** Arguably — but each input is product-required (explicit list for S11; PG-discovery for dynamic strategies; symbol_map for prefix overrides; reconciliation universe for cold-start ownership).
**Verdict:** **ESSENTIAL**
**Why this verdict:** Each input serves a different real product requirement (S11 is SPOT with no PG coverage; S2/S3/S7/S8 use dynamic discovery; symbol_map handles 1000-prefix; reconciliation universe handles cold-start). The audit's verification (W-6) confirmed all 10 live strategies have their 5 sources agreeing in production. The complexity is irreducible without dropping a real feature.
**If accidental, what would replace it?** N/A.
**Risk of leaving it:** Low — load-bearing.

### L3-07 · `strategies.d/` overlay + `STRATEGIES_DIR=` mount + per-strategy `STRATEGY.md` + 2 empty `__init__.py`
**LoC / surface impact:** N_register = 5 / N_deploy = 3 / N_total = 8 unique files per new strategy (`03_change_amplification_trace.md`). README claims "3"; reality 9 mandatory + 6 conditional = 15 sources.
**Origin:** Plug-in host design — strategies are bind-mounted from a separate repo; the empty `__init__.py` files are Python namespace markers required by `ImportableStrategyConfig`.
**What it buys us:** True BYOS — strategies live in their own repo; platform has zero strategy-specific commits per add (confirmed: 2026-05-17 added 4 strategies with 0 NT-V3 platform commits).
**What it costs us:** 8 touch-points per add; 15 sources must agree at runtime; the `STRATEGIES_DIR` env var + bind-mount couples deploy to host directory layout.
**Could a simpler thing work?** Arguably the 2 empty `__init__.py` files could be 1 (or auto-created by a setup script). But the broader pattern is product-required.
**Verdict:** **ESSENTIAL** (with minor accidentals — see L3-08, L3-09).
**Why this verdict:** Pure-plug-in BYOS is the architecture decision; zero platform commits per strategy add is the headline product feature. The 8 files split across two repos is the cost of that decision and the cost is low (8 files / strategy is very small for a trading platform). The 15-source agreement is partially accidental (see L3-01) but the bind-mount layout itself is essential.
**If accidental, what would replace it?** N/A.
**Risk of leaving it:** Low — load-bearing.

### L3-08 · `Module:Class` `strategy_path` indirection
**LoC / surface impact:** `strategy_path: "ModuleName:StrategyClass"` + `config_path: "ModuleName:StrategyConfigClass"` in every YAML (`run.py:14` documents the contract).
**Origin:** NT-core's `ImportableStrategyConfig` requires it.
**What it buys us:** Declarative loading; no Python registry needed; the strategy class never imported until needed.
**What it costs us:** Strategy authors must remember to use `:` not `.`; one indirection.
**Could a simpler thing work?** Not really — NT-core mandates this shape.
**Verdict:** **ESSENTIAL**
**Why this verdict:** NT-core contract; not negotiable without forking NT-core.
**Risk of leaving it:** N/A.

### L3-09 · `setup-host-dirs.sh` hardcoded 4-strategy list
**LoC / surface impact:** `scripts/setup-host-dirs.sh:68-71` for-loop hardcodes `s1-vd s1-vd-v12-bidir at-v11-ho ns4dca` — frozen early-2026 fleet of 4. AUD-037 CRITICAL FIRING NOW (6 of 10 strategy log dirs `root:root`; `logs/s2-zvwap-strategy/` **empty after 4 days**).
**Origin:** Pre-dynamic-universe era; the 4-strategy fleet was hardcoded; subsequent additions never edited it.
**What it buys us:** Nothing — the loop is fully autodiscover-able.
**What it costs us:** Every new strategy needs a manual `mkdir -p ./logs/<alias>` + chown OR docker auto-creates the dir as `root:root` and the strategy container (UID 1000) silently can't write logs.
**Could a simpler thing work?** Yes — replace with the same `strategies.d/*.yml` glob that 4 other scripts use (`start.sh:60`, `stop.sh:13`, `restore.sh:54`, `emergency-restart.sh:39`).
**Verdict:** **ACCIDENTAL** (also FIRING NOW).
**Why this verdict:** Hardcoded list in a glob-discovery codebase is dispositive. The autodiscovery pattern already exists in 4 sibling scripts. Production logs are being lost right now (AUD-037).
**If accidental, what would replace it?** 6-line glob loop matching `start.sh:60`.
**Risk of leaving it:** **CRITICAL** — manifesting now.

### L3-10 · 16-gate registry uniformity (violated by 4 cardinalities)
**LoC / surface impact:** `GATE_REGISTRY.md` declares 17 gates; live YAMLs have `{12, 14, 15, 16}` distinct gate-counts (AUD-036). S4 + S5 both missing `gvwap_macro_enabled` (audit listed only S5).
**Origin:** Each gate added to the registry as it landed; backward compat allowed YAMLs to silently omit (cf. L3-04).
**What it buys us:** Nothing — the registry's claim of uniformity is fictional.
**What it costs us:** NUI dashboard shows a uniform toggle menu while operator-visible YAML omits half a panel. Combined with L3-04, copy-paste from S5 with a typo creates a silent-misconfig.
**Could a simpler thing work?** Yes — CI test asserting every YAML has every registered gate key (false default is fine).
**Verdict:** **ACCIDENTAL**
**Why this verdict:** The contract exists in `GATE_REGISTRY.md:5` ("every strategy YAML must list every gate in this registry"); the enforcement does not.
**If accidental, what would replace it?** `tests/test_w_gate_registry_uniformity.py` + add 4 gates to S5 + 2 gates to S4.
**Risk of leaving it:** **MEDIUM** — invisible drift across the fleet.

### L3-11 · 5-mixin canonical MRO enforced by test but actually drifted
**LoC / surface impact:** `MIXIN_ORDER.md:94-99` declares canonical 5-mixin MRO; S1/S6/S11 (4 strategies) diverge — currently missing `SLGateMixin` + `DailyPnLKillMixin` (per Phase 3 verification, AUD-006).
**Origin:** Mixins added incrementally; older strategies retrofitted as PRs landed; not all retrofits done.
**What it buys us:** Older strategies don't break when mixins are added.
**What it costs us:** Two camps of strategies with different lifecycle event semantics. `on_order_denied` logging assumed by `OrderLifecycleMixin` silently no-ops on outliers.
**Could a simpler thing work?** Parametrize `test_mixin_mro.py` over **all** live strategy classes and assert canonical MRO.
**Verdict:** **ACCIDENTAL-BUT-SUNK**
**Why this verdict:** Retrofit is mid-progress (the 4 outliers gained `OrderLifecycleMixin` since the audit was filed). The fix per `feedback_backtest_before_indicator_swap.md` requires backtest re-validation, which costs real time per strategy.
**If accidental, what would replace it?** Complete retrofit; ship G7 per `MIXIN_ORDER.md:94-99`.
**Risk of leaving it:** **MEDIUM** — cross-cutting bug class.

---

## Layer 4 — System Architecture

### L4-01 · BYOS plug-in mandate but 15 sources must agree
**LoC / surface impact:** Headline 15 config sources (`02_config_source_map.md §4.2`); README claims 3.
**Origin:** Plug-in design (essential — see L3-07); per-source accumulation (accidental — L3-01, L3-02, L3-04, L3-09).
**What it buys us:** Zero platform commits per strategy add. Real and load-bearing.
**What it costs us:** 15 must-agree sources. README/reality gap erodes trust.
**Could a simpler thing work?** Drop from 15 → 9 by collapsing per-row accidentals (L3-01 W-6 collapse 5→2 for strategy_id; L2-01 collapse 22→1 DSN; L4-04 collapse health-monitor static list; L4-05 collapse `_ALLOWED_*` whitelists from NT-core introspection).
**Verdict:** **ESSENTIAL** (the BYOS mandate) wrapped in **ACCIDENTAL** (the 15-source state). The per-row accidentals are catalogued above.
**Why this verdict:** The mandate is product-essential; the 15-source state is the sum of accidentals already counted, not a separate item.
**If accidental, what would replace it?** N/A at this layer — addressed by per-source items above.
**Risk of leaving it:** Already addressed per-row.

### L4-02 · Bridge stays permanent (Phase 7 cancelled) yet two command sockets persist
**LoC / surface impact:** Bridge is permanent (`WS3_OPTION_E_PLAN.md §0.2`); two command sockets per L1-04.
**Origin:** Phase 7 cancelled 2026-05-03 (bridge stays); the dead LISTEN command path was not deleted simultaneously.
**What it buys us:** Bridge permanence is essential (per `WS3_OPTION_E_PLAN.md §0.2` — independent failure domains, different update cadences, forensic redundancy, strategy-friendly schema, log-truth filter ownership, ~zero operational cost). Two command sockets is **not** essential.
**What it costs us:** L1-04 — auditor confusion, doc-vs-code drift.
**Could a simpler thing work?** Keep bridge; delete LISTEN command handler (the dead branch).
**Verdict:** Bridge: **ESSENTIAL**. Dual command sockets: **ACCIDENTAL** (already counted as L1-04).
**Why this verdict:** Bridge's 6 stated rationales are real; CDC translator is the observability layer; bridge is the trading data plane. They are distinct and load-bearing. The two-sockets issue is unrelated leftover scaffolding.
**Risk of leaving it (bridge):** N/A. Risk of leaving the dual socket: see L1-04 HIGH.

### L4-03 · NT-core + custom wrapper layered runtime
**LoC / surface impact:** NT-core vendored (`nautilus_core/` ~hundreds of MB); custom wrapper = bridge + SDK + manager + CDC translator + relay + health-monitor.
**Origin:** Architectural choice — vendor NT-core (locked to 1.224.0); wrap it for operator UX.
**What it buys us:** All of NT-core's trading engine (OMS, risk, exec, data engine, MessageBus, cache, persistence) — replacing this would mean writing a trading platform from scratch (years of work).
**What it costs us:** NT-core upgrade lag (the `_ALLOWED_*` whitelists at L4-05 are the symptom).
**Could a simpler thing work?** No.
**Verdict:** **ESSENTIAL**
**Why this verdict:** NT-core IS the trading platform; everything else is glue. The wrapper layer's complexity is justified by NT-core's capability.
**Risk of leaving it:** N/A.

### L4-04 · One container per strategy (vs one process with N TradingNodes)
**LoC / surface impact:** 10 strategy containers per `docker-compose.yml` overlay model; AUD-046 currently firing -1003 rate-limit cascade because each container instantiates `InstrumentProviderConfig(load_all=True)` independently (6 sites in `run.py`).
**Origin:** Independent failure domain per strategy; OOM in one doesn't crash others; Docker-native restart isolation.
**What it buys us:** Real — independent crashes, independent restarts, independent log streams, independent memory ceilings, independent secrets scoping.
**What it costs us:** N×Binance instrument-load on cold restart (-1003 storm now firing for s4-ralli-v1 + s1-vd-v12-bidir, AUD-046); duplicate process overhead.
**Could a simpler thing work?** Partially — share instrument-load via a sidecar that publishes via `instruments.parquet`; strategies start with `load_ids=[]`. That doesn't change the container model.
**Verdict:** **ESSENTIAL**
**Why this verdict:** Independent failure domains are non-negotiable for live trading (OOM in one strategy must not crash others). The instrument-load fan-out is a real cost but it's a **different** problem — solvable with a shared instruments sidecar without changing container topology.
**If accidental, what would replace it?** N/A; the instrument-load fix is the right scope (AUD-046 fix).
**Risk of leaving it (container model):** N/A. **Risk of instrument fan-out:** HIGH (firing now).

### L4-05 · NT-V3 / Nautilus_Strategies repo split with bind-mounted strategies
**LoC / surface impact:** Two-repo split; `STRATEGIES_DIR` env var; bind-mount into containers.
**Origin:** Strategies have independent lifecycles + git ownership + permissions from the platform; separate repo isolation.
**What it buys us:** Clean separation — strategy authors don't need platform commit access; platform CI doesn't slow strategy iteration; strategy backtest history lives near strategy code.
**What it costs us:** "Keep repos synced" feedback memory exists (`feedback_keep_repos_synced.md`); orphan tree `strategy_actor/shared/` is partial evidence of repo-split drift.
**Could a simpler thing work?** Monorepo — but the user's MEMORY.md `feedback_strategies_separate_repo.md` explicitly mandates the split.
**Verdict:** **ESSENTIAL** (user-mandated, plus real isolation benefits).
**Why this verdict:** User preference is explicit. The orphan tree is the symptom of incomplete cleanup, not of the split itself.
**Risk of leaving it:** N/A.

### L4-06 · 76 `except ImportError` silent-suppression sites across the platform
**LoC / surface impact:** 76 sites across both repos (`grep -rn "except ImportError" --include="*.py"` excluding nautilus_core/__pycache__/tests). 17 in `manager.py` alone (AUD-048).
**Origin:** Same as L1-05 — defensive coding during multi-layout evolution.
**What it buys us:** Boot tolerance.
**What it costs us:** **Silent fallback hides production failures.** AUD-001 is the prototypical case: both ImportErrors fire silently in the manager container and the system runs on `_fallback_normalize_logical_symbol`.
**Could a simpler thing work?** Yes — one import shape per service + lint rule banning `except ImportError` in non-test code.
**Verdict:** **ACCIDENTAL**
**Why this verdict:** Same root as L1-05 + L3-03; pervasive across platform. The cost ratio is bad — every silent fallback is a potential incident; the benefit (multi-layout tolerance) is solvable with one canonical shape.
**If accidental, what would replace it?** Single import shape + loud failure.
**Risk of leaving it:** **MEDIUM** — incident-class.

### L4-07 · `nautilus.strategy_id` Docker label is the registration discovery mechanism
**LoC / surface impact:** Each overlay sets `labels: nautilus.strategy_id`, `nautilus.monitor: "true"`; discovery via `docker ps --filter label=...` in `health_monitor.py:54`, `watchdog.sh:23`, `emergency-restart.sh:21`, `restore.sh:58`, `cutover-from-v2.sh:55`.
**Origin:** Label-based discovery — zero-touch registration.
**What it buys us:** Adding a strategy requires no edit to any of these scripts. Real and load-bearing — this is what makes BYOS work.
**What it costs us:** Couples to Docker (same coupling as L1-03), and the label format is unstated convention (no schema).
**Could a simpler thing work?** Not without giving up the BYOS auto-discovery property.
**Verdict:** **ESSENTIAL**
**Why this verdict:** Zero-touch fleet expansion is the headline product feature. Label-based discovery is its mechanism. The Docker coupling is shared with L1-03 (which is accidental) but here it's the right tool.
**Risk of leaving it:** N/A.

### L4-08 · Health-monitor uses `docker ps --filter label=nautilus.monitor=true` for fleet discovery
**LoC / surface impact:** `health_monitor.py:54` (strategy discovery via label); `docker-compose.yml:591` (`HEALTH_MONITOR_CONTAINERS` hardcoded for **platform** services).
**Origin:** Strategies = autodiscover via label; platform services = hardcoded comma-list. Inconsistent.
**What it buys us:** Strategy autodiscovery is essential (per L4-07). Platform hardcoded list is just an oversight.
**What it costs us:** Adding a new platform service (e.g. future `nt-v3-pgbouncer`) requires a compose edit + restart. Asymmetric add-flow.
**Could a simpler thing work?** Yes — add `nautilus.monitor=true` to every platform service (8 one-line additions); drop `HEALTH_MONITOR_CONTAINERS`.
**Verdict:** **ACCIDENTAL** (the platform half — the static list).
**Why this verdict:** The asymmetry has no design rationale — pure inconsistency.
**If accidental, what would replace it?** Label every platform container; unify discovery.
**Risk of leaving it:** **LOW** — cosmetic but symptomatic of the same anti-pattern.

### L4-09 · The orphan `NT-V3/strategy_actor/shared/` tree (11,330 LoC)
**LoC / surface impact:** 25 .py files, 11,330 LoC, 16 byte-identical to live, 10 drifted (AUD-001 verified). Only importer is `manager.py:91-100` whose 2 ImportError tiers BOTH fail in the manager container.
**Origin:** Pre-bind-mount era — strategies were rsync'd. After bind-mount became canonical, this tree was never deleted.
**What it buys us:** Nothing — the tree is not in any container's PYTHONPATH; runtime always uses the bind-mounted live copy.
**What it costs us:** 11,330 LoC of grep-noise. Future audits land on the wrong tree. IDE go-to-definition picks the orphan. 4 platform docs (ARCHITECTURE.md:141-145, STRATEGY_DEPLOYMENT.md:58/92, SDK_INTEGRATION.md:658) still cite it as canonical — auditor doc-vs-code mismatch.
**Could a simpler thing work?** Delete the tree + update the 4 doc citations (one PR per AUD-NEW-A).
**Verdict:** **ACCIDENTAL** — biggest pure dead-code mass.
**Why this verdict:** Same as L2-07 plus broader scope (the whole tree, not just the bridge file). Nothing imports it at runtime. 100% removable.
**If accidental, what would replace it?** Delete + update docs. AUD-001 effort: S.
**Risk of leaving it:** **HIGH** (cognitive load only) but **CRITICAL** in the audit's severity ranking.

### L4-10 · WS-1 / WS-2 / WS-3 workstreams' overlapping interim solutions
**LoC / surface impact:** WS-1 Storage Tiering (in flight, Stage 1 done); WS-2 Reconciliation Refactor (shipped 2026-05-01 INTERIM, `[3.1.8]`); WS-3 Option E (shipped Phase 5, `[3.1.14]`, Phases 6+7 CANCELLED).
**Origin:** Three parallel workstreams added complexity in waves; each was scoped to fix the prior wave's gaps without disrupting live trading.
**What it buys us:** Continuous production with each wave hardening the previous. Real — the platform never went down.
**What it costs us:** Multiple interim states overlap. WS-2 Stage 5 RE-SCOPED (drops deferred to WS-3 Phase 6, which got cancelled). WS-2's "manager never writes" became refuted (L1-06). The WS-3 Phase 7 cancel left the LISTEN dead code in place (L1-04).
**Could a simpler thing work?** A "big bang" cutover would have been higher-risk; the interim-per-wave approach was correct.
**Verdict:** **ACCIDENTAL-BUT-SUNK**
**Why this verdict:** Each individual wave was right; the cumulative interim state carries dead code (Phase 7 cancellation leftovers, WS-2 dropped scope items). Cleaning up would be a "tidy WS-3 cancellation" task — moderate effort, low urgency.
**If accidental, what would replace it?** A WS-cleanup phase that deletes the dead LISTEN handler, retires `pg_dual_write.py`, updates ARCHITECTURE.md §3.2.
**Risk of leaving it:** **LOW-MEDIUM** — accumulates over time.

---

## §5 Summary tables

### 5.A · By layer × verdict

| Layer | # ACCIDENTAL items | # ESSENTIAL items | # ACCIDENTAL-BUT-SUNK | Total LoC tagged ACCIDENTAL |
|-------|--------------------:|-------------------:|----------------------:|----------------------------:|
| L1 NUI | 7 (L1-01, L1-02, L1-03, L1-04, L1-05, L1-06, L1-07, L1-08) — 8 total | 0 | 1 (L1-09) | ~12,000 (L1-01 ~5,300 if route-split + L1-02 ~6,290 + L1-04 ~60 + L1-08 ~25 + L1-05/L1-07 ~150) |
| L2 DB | 6 (L2-01, L2-03, L2-04, L2-05, L2-06, L2-07, L2-09 partial, L2-10) — 8 total | 1 (L2-09 queue itself) | 2 (L2-02, L2-08) | ~12,000 (L2-07 ~11,330 + L2-01 ~250 LoC saved + L2-03/L2-04/L2-05/L2-06/L2-10 ~300) |
| L3 Wiring | 5 (L3-01, L3-02, L3-03, L3-04, L3-09, L3-10) — 6 total | 3 (L3-06, L3-07, L3-08) | 2 (L3-05, L3-11) | ~200 LoC + 4 silent-failure classes |
| L4 System | 2 (L4-06, L4-08) | 4 (L4-03, L4-04, L4-05, L4-07) + bridge-half of L4-02 | 2 (L4-09, L4-10) | ~11,500 (L4-09 ~11,330 + L4-06 site-by-site) |

**Aggregate totals across 40 items inventoried:**
- ACCIDENTAL: **22** items
- ESSENTIAL: **8** items
- ACCIDENTAL-BUT-SUNK: **7** items
- (3 items have mixed verdicts split across sub-components: L1-04 socket dual, L2-09 queue+dead-LISTEN, L4-02 bridge+sockets, L4-04 container model+instrument fan-out)

**Total LoC tagged ACCIDENTAL (sum):** ~18,200 LoC pure deletion (L1-02 V2 dashboard 6,290 + L2-07/L4-09 orphan tree 11,330 + L4-09's `gates.py` 506 + L1-08 doc cleanup ~25) PLUS ~5,300 LoC of moves (L1-01 route extraction, net 0 deletion but 5,327 LoC partitioned) PLUS the silent-failure surfaces that aren't LoC-quantifiable (L3-01 strategy_id 5→2, L2-01 DSN 22→1, L3-04 forbid_unknown_fields).

### 5.B · Top 10 highest-leverage removable complexity

Ranked by **(LoC × failure-rate × developer-cost-per-add)**. Live-firing-now scenarios bumped up.

| Rank | Item | Verdict | LoC removable | Touchpoints removed | Failure modes prevented |
|---:|---|---|---:|---:|---|
| 1 | **L3-04 · `forbid_unknown_fields=True` (AUD-035)** | ACCIDENTAL | ~10 LoC added | 0 (it's an addition) | Every YAML typo → silent dataclass default. The single highest-leverage fix in the entire audit. |
| 2 | **L4-09 / L2-07 · Orphan `strategy_actor/shared/` tree (AUD-001)** | ACCIDENTAL | **11,330 LoC** | 1 import fallback collapsed; 24 ghost modules dropped from grep | Auditor mis-direction; IDE go-to-def to wrong tree; manager.py:91-100 silent fallback (AUD-002 partial) |
| 3 | **L1-02 · V2 dashboard + vendor JS (AUD-003)** | ACCIDENTAL | **6,290 LoC + 4.3 MB image** | Dead `/v2` route, dead vendor/ | Cognitive load on every diff; image bloat |
| 4 | **L3-09 · setup-host-dirs.sh hardcoded list (AUD-037)** | ACCIDENTAL **FIRING NOW** | -3 LoC + 6 LoC autodiscovery | 1 silent failure surface | Silent log loss (6 of 10 strategy log dirs `root:root`; `logs/s2-zvwap-strategy/` empty after 4 days) |
| 5 | **L2-01 · 22+ PG DSN resolvers (AUD-025)** | ACCIDENTAL | ~250 LoC across 21 sites | 22 → 1 resolver | DSN-resolution incident class (2026-05-18 S3 restart loop already fired) |
| 6 | **L1-01 · manager.py 5,327-LoC monolith (AUD-002)** | ACCIDENTAL | Net 0 (move, not delete) | 118 routes → 6 routers | Review diff-volume; module-scope global leaks; partial extraction trap |
| 7 | **L3-01 · strategy_id 5-source agreement (AUD-040 + W-6/W-8)** | ACCIDENTAL | 5 sources → 2 | 1 W-6 CI test (5 lines) covers it | Copy-paste hazard on every strategy add (the user's "too many places" complaint) |
| 8 | **L1-04 · Dual command sockets (AUD-007)** | ACCIDENTAL | ~60 LoC handler + ~25 LoC docs | 2 sockets → 1 | Auditor confusion; doc-vs-code drift in ARCHITECTURE.md §3.2 |
| 9 | **L1-07 · telegram-relay YAML reparse (AUD-009 FIRING NOW)** | ACCIDENTAL | ~120 LoC | 7 metadata sources → 6 | 9 of 10 strategies' `/strategy_config` Telegram replies sparse (AUD-009) |
| 10 | **L4-06 · 76 silent ImportError sites (AUD-048)** | ACCIDENTAL | -75 sites (keep 1) | 1 lint rule | Every AUD-001-class silent fallback |

**Subtotal removable:** ~18,200 LoC pure deletion + ~5,300 LoC moved + 4 firing-now production incidents resolved.

### 5.C · 3 ESSENTIAL items most often mistaken for accidental

1. **Bridge actor permanence (WS-3 Phase 7 cancelled).** Looks like "didn't finish the cleanup" — it's actually a 7-reason architectural decision (`WS3_OPTION_E_PLAN.md §0.2`): independent failure domains, different cadences, forensic redundancy, strategy-friendly schema, log-truth filter ownership, ~zero op cost. Removing the bridge would weld bridge-writes-to-PG and CDC-translator-writes-to-PG into one failure domain. Audit incorrectly treats "two writers" as accidental when the choice is intentional.
2. **One container per strategy (L4-04).** Looks like "wasteful — could be one process with N TradingNodes." It's actually load-bearing: independent OOM domains, independent restarts, independent secrets scoping, label-based fleet discovery. The Binance instrument-load fan-out (AUD-046) is a **separate** problem (solvable with a shared instruments sidecar — not by collapsing containers).
3. **5 universe inputs unioned at runtime (L3-06).** Looks like "five sources for one thing." Each input serves a distinct product requirement: explicit list (S11 SPOT, no PG coverage), PG-discovered (dynamic strategies S2/S3/S7/S8), `symbol_map` (1000-prefix overrides), reconciliation universe (cold-start ownership), market_cap/RC1 filter (regime). Collapsing any of them drops a real feature.

---

## §6 Recap for the user

**Headline:** Of 40 distinct complexity sources catalogued by the audit, **22 are unambiguously ACCIDENTAL** (extra unwanted changes — should be reversed), **7 are ACCIDENTAL-BUT-SUNK** (real cost-to-remove vs. live-with), and **8 are ESSENTIAL** (load-bearing and should NOT be reversed).

**Where you made extra unwanted changes — concrete answer:**
- **Layer 1 (NUI):** 7 accidental items. Biggest weight: `manager.py` monolith (route-extraction was started but never finished), V2 dashboard rollback (6,290 LoC unused since 2026-04-25), dual command sockets (`pg_notify('force_exit')` LISTEN handler with zero producers and ACK-only consumer), manager-as-PG-writer (refutes the doc), and the telegram-relay YAML re-parse (now broken in production).
- **Layer 2 (DB):** 6 accidental items. Biggest weight: 22+ PG DSN resolvers (only 1 needed; already caused S3 restart-loop incident 2026-05-18); 33 init SQL scripts run with `ON_ERROR_STOP=0` and no per-file ledger; `metadata` table KV-bag with 12 writers and asymmetric seed (7 rows for AT-V11, 1 for everyone else); SQLite-era `?` placeholder shim still active.
- **Layer 3 (Wiring):** 5 accidental items. Biggest weight: missing `forbid_unknown_fields=True` (silent YAML typo class — the single highest-leverage fix in the audit), YAML+dataclass double declaration (no validator), strategy_id 5-source manual agreement (zero tests, copy-paste hazard), `setup-host-dirs.sh` hardcoded 4-strategy list (6 of 10 strategy log dirs `root:root` RIGHT NOW), 16-gate registry uniformity violated by 4 different cardinalities.
- **Layer 4 (System):** 2 accidental items. Biggest weight: the orphan `NT-V3/strategy_actor/shared/` tree (11,330 LoC — 25 files, 16 byte-identical to live, 10 drifted, ZERO production importers); 76 silent `except ImportError` sites that mask broken production imports.

**3 firing-now incidents** that the user is paying for daily:
1. AUD-046 — Binance -1003 zombie containers (s4-ralli-v1, s1-vd-v12-bidir, ns4dca-ctl) from `InstrumentProviderConfig(load_all=True)` fan-out.
2. AUD-037 — 6 of 10 strategy log dirs `root:root`; `logs/s2-zvwap-strategy/` empty after 4 days.
3. AUD-009 + AUD-050 — Telegram `/strategy_config` returns sparse 1-row metadata for 9 of 10 strategies because `/app/configs` is not mounted.

**Top 3 removal-leverage moves (cost vs benefit):**
1. **Add `forbid_unknown_fields=True` to 8 Config subclasses.** One line per. Eliminates the single largest silent-failure surface.
2. **Delete `/home/neelesh/NT-V3/strategy_actor/`** + update 4 platform docs in the same PR. -11,330 LoC, zero behavior change.
3. **Replace `setup-host-dirs.sh:68-71` hardcoded list with the `strategies.d/*.yml` glob** that 4 sibling scripts already use. Stops live log loss within one deploy.

**3 things the audit may push you to remove that are actually load-bearing:**
1. The bridge actor (Phase 7 was correctly cancelled; rationale in `WS3_OPTION_E_PLAN.md §0.2`).
2. The one-container-per-strategy topology (independent failure domains are non-negotiable; AUD-046's instrument-load problem is a separate fix).
3. The 5-input universe union (each input is a distinct product requirement).

*Read-only audit. One new file written: `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/01_complexity_inventory.md` (this document).*
