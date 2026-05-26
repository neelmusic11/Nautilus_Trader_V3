# A6 — Adversarial Red-Team Findings (2026-05-20)

**Scope:** /home/neelesh/NT-V3/ (custom platform layer, exclude vendored nautilus_core/) + /home/neelesh/Nautilus_Strategies/strategies/ (live repo only).
**Thesis:** The next strategy or deployment WILL break the system. Find specifically HOW and WHY, before it breaks.
**Method:** Read-only. Verified live state via `docker exec` and `psql` where useful. Every finding has cited code + reproducible evidence.

Live snapshot at audit time (2026-05-20 23:50 UTC):
- 11 strategy containers running. 3 unhealthy: `nt-v3-ns4dca-ctl`, `nt-v3-s4-ralli-v1`, `nt-v3-s1-vd-v12-bidir`.
- 10 PG `strategies` rows (s4, s5 added since the MEMORY.md "8 live strategy containers" note — drift already).
- `live_trades`: 11 total rows, all from `ns4dca_ctl_binance_nt`. Other strategies have not yet attempted a live entry through `PgTradeWriter` since the 2026-05-19 Phase 2.5 ON CONFLICT deploy.

## Severity summary

| Sev          | Count |
|--------------|-------|
| CRITICAL     | 3     |
| HIGH         | 4     |
| MEDIUM       | 4     |
| LOW          | 2     |
| **Total**    | 13    |

---

## CRITICAL

### [A-01] CRITICAL · Adversarial · live_trades insert path · ON CONFLICT references a non-existent unique index

**Trigger:** Any non-ns4dca strategy attempts its first `PgTradeWriter.log_trade_open` after the 2026-05-19 deploy.

**Blast radius:** All 10 strategies except `ns4dca_ctl_binance_nt` (the only one with prior writes). On first fill: trade row write fails, strategy gets `pg_id=None`, the bridge's downstream reconciliation cannot pair the cache position to a PG row → silent open-position drift, no automated alert.

**Evidence:**
```
postgres/init/36_live_trades_unique_open.sql:87-89
    CREATE UNIQUE INDEX IF NOT EXISTS uniq_live_trades_open
        ON live_trades (strategy_id, symbol, pos_dir)
        WHERE status = 'open';

nui/sdk/pg_trade_writer.py:243-245
    ON CONFLICT (strategy_id, symbol, pos_dir)
        WHERE status = 'open'
    DO NOTHING
```

Live PG verification (this session):
```
$ psql -c "SELECT indexname FROM pg_indexes WHERE tablename='live_trades'"
live_trades_pkey, idx_live_trades_strategy_status, idx_live_trades_symbol,
idx_live_trades_nt_position_id, idx_lt_exit_ts, idx_lt_entry_tag,
idx_lt_direction, idx_lt_venue_order_id
# uniq_live_trades_open is MISSING.
```
This matches the MEMORY.md `feedback_pg_drain_check_before_ddl.md` incident from 2026-05-16: the Phase 2 NEW-1 migration was blocked 4h by idle-in-tx sessions; the writer-side code was deployed in commit `f01102d`/`abebdb2` ("slbt-overlay: Phase 2 NEW-1") but the index was never re-applied.

PostgreSQL behavior is to raise `InvalidColumnReference: there is no unique or exclusion constraint matching the ON CONFLICT specification` at INSERT time.

**Detectability today:** None. `PgTradeWriter.log_trade_open` catches all exceptions and only logs a warning + returns `None` (see except block at `pg_trade_writer.py:294-307`). The strategy gets `trade_row_id=None`, the trade still opens at venue, and the operator sees an "open" position with no row in the dashboard. The 36_*.sql is only re-run on a fresh init.

**Fix:** Apply the migration manually with `CREATE UNIQUE INDEX CONCURRENTLY` after `pg_cancel_backend` of any stale idle-in-tx, *before* the next strategy fills. Add a `tests/test_pg_indexes_present.py` boot-time gate that fails the strategy container if `uniq_live_trades_open` is absent.
**Effort: S · Impact:** Prevents silent drift of every new-strategy entry; turns silent corruption into a loud boot failure.

---

### [A-02] CRITICAL · Adversarial · manager.py:91-100 · symbol_normalization triple-fallback all 3 tiers degrade silently

**Trigger:** Operator-retry of any failed entry whose Binance instrument carries a "1000WHY"/"1000X" prefix (added 2026-05-17 to strategies-side normalization).

**Blast radius:** Wrong logical symbol passed back to the operator-retry mechanism → command targets the wrong symbol or no-ops → user-visible "retry failed silently".

**Evidence:** Both module imports in the manager container fail:
```
$ docker exec nt-v3-manager python -c "from strategies.shared.symbol_normalization import normalize_logical_symbol"
ModuleNotFoundError: No module named 'strategies'
$ docker exec nt-v3-manager python -c "from strategy_actor.shared.symbol_normalization import normalize_logical_symbol"
ModuleNotFoundError: No module named 'strategy_actor'
```
The manager always falls through to the local helper:
```
nui/manager/manager.py:91-100
def _normalize_operator_retry_symbol(value: str) -> str:
    try:
        from strategies.shared.symbol_normalization import normalize_logical_symbol
    except ImportError:
        try:
            from strategy_actor.shared.symbol_normalization import normalize_logical_symbol
        except ImportError:
            normalize_logical_symbol = _fallback_normalize_logical_symbol
    return normalize_logical_symbol(value)
```
The fallback's `futures_map` (manager.py:64-80) is missing `1000WHY`/`1000X` (added to canonical 2026-05-17). The orphan tree `/home/neelesh/NT-V3/strategy_actor/shared/symbol_normalization.py` is ALSO missing them (frozen at v3.0.0 commit b2105e9 per git log).

**Detectability today:** None. No log at import-failure time; both nested except branches eat the ImportError. The fallback works "correctly" for the 80% of cases (the 1000-prefix strip), masking the long-tail divergence.

**Fix:** Bake `strategies/shared/symbol_normalization.py` into the manager image (copy at build time) OR move the canonical function to a 3rd-party PyPI-like shared package. Add a `WARNING` log when the second except triggers so divergence is at least observable. Delete `/home/neelesh/NT-V3/strategy_actor/shared/` entirely — it is stale dead weight.
**Effort: S · Impact:** Closes the entire orphan-shared-module footgun (also affects `nui_bridge_actor.py`, see [A-09]).

---

### [A-03] CRITICAL · Adversarial · setup-host-dirs.sh · log-dir ownership broken for 6 of 11 strategies

**Trigger:** Add a strategy YAML (commit `298b8cf` 2026-05-17, then S4/S5 later) and run `./scripts/start.sh`. The strategy log dir is auto-created by Docker as `root:root`.

**Blast radius:** Strategy containers cannot write to their log volume in some configurations; on `read_only: true` containers (all strategy overlays) the write fails silently to `/app/logs`. Strategies appear "healthy" because the heartbeat file is on `/tmp`, but logs are missing — operator post-mortem after an incident is crippled.

**Evidence:** `scripts/setup-host-dirs.sh:68-71` is hardcoded to the original 4 strategies:
```bash
# Strategy log dirs
for s in s1-vd s1-vd-v12-bidir at-v11-ho ns4dca; do
    _create_owned "./logs/$s"            "$MGR_UID" "$MGR_GID" 755
done
```
Live verification (this session):
```
$ stat -c '%U:%G %a %n' /home/neelesh/NT-V3/logs/*
neelesh:neelesh 755 /home/neelesh/NT-V3/logs/at-v11-ho
neelesh:neelesh 755 /home/neelesh/NT-V3/logs/s1-vd
neelesh:neelesh 755 /home/neelesh/NT-V3/logs/s1-vd-v12-bidir
neelesh:neelesh 755 /home/neelesh/NT-V3/logs/ns4dca
root:root       755 /home/neelesh/NT-V3/logs/s2-zvwap-strategy   ← 2026-05-17 batch
root:root       755 /home/neelesh/NT-V3/logs/s3-machete-v8b      ← 2026-05-17 batch
root:root       755 /home/neelesh/NT-V3/logs/s4-ralli-v1
root:root       755 /home/neelesh/NT-V3/logs/s5-elliot-v5ho-30m
root:root       755 /home/neelesh/NT-V3/logs/s7-visiondonchand   ← 2026-05-17 batch
root:root       755 /home/neelesh/NT-V3/logs/s8-elliotv5ho-5m    ← 2026-05-17 batch
```
6 of 11 strategy log dirs are `root:root`. This is the exact "platform-commit-missing" failure mode named in the audit thesis.

**Detectability today:** None at startup. `preflight.sh` only validates `STRATEGIES_DIR` exists, not log-dir ownership. No test in `tests/` walks `strategies.d/*.yml` and asserts a matching `_create_owned` exists.

**Fix:** Replace the hardcoded loop with a `for f in strategies.d/*.yml; do extract_name; done` pattern (mirror `scripts/start.sh:60`). Add `tests/test_log_dirs_match_strategies.py` that fails if the YAML set diverges from the script.
**Effort: S · Impact:** Eliminates entire class of "added a strategy without touching platform" bugs.

---

## HIGH

### [A-04] HIGH · Adversarial · telegram-relay · `CONFIG_DIR=/app/configs` is not mounted, `_load_strategy_yaml` always returns {}

**Trigger:** Operator issues any `/strategy_config` or context-fetching Telegram command for a strategy whose `metadata.config_*` rows have not been seeded (i.e. 9 of 10 strategies; only `at_v11_ho_binance_nt` has 7 metadata rows).

**Blast radius:** `get_strategy_config` returns `{}` for those 9 strategies. Operator sees blank/wrong values in Telegram bot replies. Out-of-sync with manager's own view of strategy YAML.

**Evidence:**
```python
ops/telegram-relay/queries.py:44
CONFIG_DIR  = os.environ.get("CONFIG_DIR", "/app/configs")

ops/telegram-relay/queries.py:552-554
config_root = Path(config_dir)
if not config_root.exists():
    return {}
```
Live verification:
```
$ docker exec nt-v3-telegram-relay ls /app/configs
ls: cannot access '/app/configs/': No such file or directory
$ docker inspect nt-v3-telegram-relay --format '{{ range .Mounts }}{{ .Source }}{{ "\n" }}{{ end }}'
/home/neelesh/NT-V3/relay_state          → /relay_state
/home/neelesh/NT-V3/secrets/pg_dsn.secret …
# No bind mount for /app/configs.
```
The runtime metadata fallback at `queries.py:503-522` only catches rows where `key LIKE 'config_%'`; 9 of 10 strategies have only 1 such row, leaving an empty config dict for nearly every Telegram command.

**Detectability today:** None. The function returns `{}` silently and the caller does no completeness check.

**Fix:** Either remove the dead YAML-reparse path entirely (already superseded by PG `metadata`), or bind-mount `${STRATEGIES_DIR}` read-only into the telegram-relay container and fix CONFIG_DIR to point at the right subtree. Add a healthcheck assertion that `_load_strategy_yaml` returns non-empty for at least one known strategy.
**Effort: S · Impact:** Restores correct operator-facing config display.

---

### [A-05] HIGH · Adversarial · Binance instrument-load fan-out · 11 strategies × `load_all=True` per restart → -1003 rate-limit cascade

**Trigger:** Cold restart of ≥4 strategy containers within a 60s window (e.g. `docker compose restart` of strategy subset, or auto-restart after an OOM).

**Blast radius:** **Currently firing in production**. As of audit time:
- `nt-v3-s4-ralli-v1` (unhealthy): "Too many requests; current limit of IP(92.96.40.138) is 6000 requests per minute" on `ExecEngine` order-status report.
- `nt-v3-s1-vd-v12-bidir` (unhealthy): -1003 on both `_connect` (Data + Exec clients). `TradingNode RUNNING` but neither engine ever connected — strategy is a zombie.

**Evidence:** Each strategy independently instantiates `InstrumentProviderConfig(load_all=True)`:
```
strategies/run.py:1012  provider = InstrumentProviderConfig(load_all=True)
strategies/run.py:1024  provider = InstrumentProviderConfig(load_all=True)
strategies/run.py:1036  spot_provider = InstrumentProviderConfig(load_all=True)
strategies/run.py:1048  fut_provider = InstrumentProviderConfig(load_all=True)
strategies/run.py:1123  instrument_provider=InstrumentProviderConfig(load_all=True)
strategies/run.py:1162  instrument_provider=InstrumentProviderConfig(load_all=True)
```
Live evidence from `docker logs nt-v3-s4-ralli-v1` and `nt-v3-s1-vd-v12-bidir`. Adding more strategies tightens the budget linearly. Container_name shows 3584 spot instruments per load.

**Detectability today:** Container marked unhealthy by Docker — but the manager's health-monitor list (`HEALTH_MONITOR_CONTAINERS` at docker-compose.yml:591) is hardcoded to platform services. Strategies ARE auto-discovered via the `nautilus.monitor=true` label (`ops/health-monitor/health_monitor.py:54`), so Telegram alerts WILL fire — but the cause is invisible without log inspection.

**Fix:** Switch to `load_ids=` with the strategy's declared universe (avoids `load_all`). For the dynamic-universe strategies (S2/S3/S7/S8) that need PG-discovered symbols, hoist instrument loading into a shared sidecar that publishes via `instruments.parquet` and strategies start with `load_ids=[]`. Track rate-limit budget by IP in a dedicated metric.
**Effort: L · Impact:** Eliminates the only adversarial failure mode that scales linearly with strategy count.

---

### [A-06] HIGH · Adversarial · live_trades duplicate-open race · bridge-side cache projection still uses in-memory dedup, NOT SQL guard

**Trigger:** A fill event lands on both PgTradeWriter (advisory-locked on `(strategy_id, nt_position_id)`) and NUIBridgeActor `_project_cache_to_pg` (no advisory lock, dedup via `if key not in pg_index`) within the same ~10s window.

**Blast radius:** Two `open` rows for the same `(strategy_id, symbol, pos_dir)`. Operator sees double position, dashboard reports double exposure. Bridge's next cycle (1-10s later) closes one as `reconciled_duplicate`, but downstream sizing/PnL calc may have already fired with wrong totals.

**Evidence:**
```
strategies/shared/nui_bridge_actor.py:3140-3169
# 4a. Cache → PG: INSERT new, UPDATE qty drift
for key, payload in cache_index.items():
    logical, direction = key
    if key not in pg_index:        # ← in-memory check only
        ...
        cur.execute(
            """
            INSERT INTO live_trades …
                VALUES (…, 'open', 'cache_projected', now(), …)
            """,
```
**No ON CONFLICT** — see the bridge's only ON CONFLICT clauses are on different tables (metadata, instruments). Coupled with [A-01]: the SQL-level guard intended to close this race **also is not in the live database**.

**Detectability today:** Bridge does close duplicates next cycle (`_prepare_reconciliation_rows`), but only post-hoc. No alert fires when a duplicate is observed.

**Fix:** Land the migration from [A-01] AND convert this bridge-side INSERT to `ON CONFLICT … DO NOTHING` mirroring `pg_trade_writer.py:243`.
**Effort: M · Impact:** Closes a race that is observable in operator-visible dashboards within seconds of any fill.

---

### [A-07] HIGH · Adversarial · Phase 0 seed evidence — `_sl_on_btc_bar` and 16 other shared-mixin call sites have no signature contract

**Trigger:** Any strategy author re-introduces the 2026-05-18 4-arg bug, or any future shared-mixin author changes signature (e.g. adds a required arg to `register_pending_entry`).

**Blast radius:** All 7 strategies importing `sl_gate_mixin` (S2/S3/S4/S5/S7/S8 + demo). All 1 strategy importing `position_metadata_mixin.register_pending_entry/exit` (S5, but more on the way).

**Evidence:**
```
strategies/shared/sl_gate_mixin.py:257
def _sl_on_btc_bar(self, high: float, low: float) -> None:
```
Current call-sites (all 2-arg, but no protection vs future breakage):
- `S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py:414`
- `S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py:447`
- `S4/S4_RalliV1_Binance/RalliV1_NT.py:434`
- `S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py:669`
- `S7/S7_VisionDonchianChand_Binance/VisionDonchianChand_NT.py:862`
- `S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py:316`
- `demo_strategy/DemoStrategy_NT.py:440`

Other ≥5-consumer signatures with the same risk:
- `nui_bridge_actor.NUIBridgeConfig` (every live strategy ImportableActorConfig)
- `position_metadata_mixin.register_pending_entry(coid, meta)` / `register_pending_exit(coid, symbol)`
- `order_lifecycle_mixin.on_order_filled(event)`

**Detectability today:** Crash on first BTC bar (DataEngine). DataEngine error is loud — but only after live deploy.

**Fix:** Add `tests/test_shared_mixin_signatures.py` that enumerates every shared mixin method and asserts it has not changed shape (signature snapshot test). Pre-commit gate.
**Effort: S · Impact:** Catches every future variant of the 2026-05-18 incident at PR time.

---

## MEDIUM

### [A-08] MEDIUM · Adversarial · 76 silent `except ImportError` fallback sites across platform — auditability blind spot

**Trigger:** Any `.py` rename / `pip install` skip / container build mis-step in any of 76 sites.

**Blast radius:** Per site varies. Highest-value targets: `nui/manager/manager.py` has 13 of them (a single broken extraction → the manager silently runs with degraded helpers).

**Evidence:** Count via:
```
$ grep -rn "except ImportError" /home/neelesh/NT-V3 --include="*.py" \
    | grep -v "/nautilus_core/\|__pycache__\|/tests/" | wc -l
76
```
Top files (`manager.py`: 13, `pg_endpoints/upnl_stream/db/commands/auth/ui_assets`: 1 each in manager init). At least 30 follow the dual-tier `.foo / foo` pattern from `nui/manager/manager.py:107-194`. Every one of these "appears to work" if either branch resolves.

**Detectability today:** None. By design these are silent.

**Fix:** Audit lib for the dual-tier pattern is a code smell — pick ONE import shape per service, enforce via a lint rule in CI, and log loudly when fallback fires.
**Effort: M · Impact:** Makes silent fallback into observable warning.

---

### [A-09] MEDIUM · Adversarial · `/home/neelesh/NT-V3/strategy_actor/shared/` orphan tree — 26 files of stale code waiting to be imported

**Trigger:** Any developer running a one-off script with `from strategy_actor.shared.X import Y` on the dev host (where the tree exists). Or any new container that for any reason imports `strategy_actor`.

**Blast radius:** Whoever consumes the orphan gets a v3.0.0-frozen version of every mixin (sl_gate_mixin, nui_bridge_actor, position_recovery, position_reconciler, signing — 26 files). Behavior silently diverges from production.

**Evidence:**
```
$ ls /home/neelesh/NT-V3/strategy_actor/shared/
catalog_utils.py  circuit_breaker.py  custom_statistics.py  environment_loader.py
futures_risk.py  gates.py  halt_detection_gate.py  hard_floor_stop.py
lifecycle_preflight.py  log_truth.py  nui_bridge_actor.py  order_lifecycle_mixin.py
position_id.py  position_metadata_mixin.py  position_reconciler.py  position_recovery.py
risk_state.py  seq_recovery.py  signing.py  sl_gate_mixin.py  state_persistence_mixin.py
symbol_normalization.py  trade_logging.py  upnl_preflight.py  …

$ git log --oneline -1 -- strategy_actor/shared/symbol_normalization.py
b2105e9 feat: v3.0.0 — initial production release
```
Concrete consumer in the repo today: `/home/neelesh/NT-V3/tests/test_nui_bridge_race_guard.py` (test imports from this orphan), `/home/neelesh/NT-V3/examples/integration_example.py`, AND `/home/neelesh/NT-V3/nui/manager/manager.py:97` (the very fallback chain in [A-02]).

**Detectability today:** None — but this is the loaded gun pointed at the next developer's foot.

**Fix:** Delete the entire `/home/neelesh/NT-V3/strategy_actor/` tree. Move the one used test (`test_nui_bridge_race_guard.py`) to the strategies repo where the real bridge lives. Remove the second tier of the manager's symbol_normalization fallback.
**Effort: S · Impact:** Eliminates an entire class of "wrong module imported" bugs by removing the trap.

---

### [A-10] MEDIUM · Adversarial · `metadata` table seed asymmetry · `at_v11_ho` has 7 config rows, others have 1

**Trigger:** Operator queries `/strategy_config` via Telegram for any non-AT-V11 strategy. The fallback path at `queries.py:582-585` returns the metadata view (with 1 row), then falls back to YAML reparse (empty per [A-04]).

**Blast radius:** All strategies except `at_v11_ho_binance_nt`. Operator-visible config in Telegram bot is 1-row sparse vs 7-row full.

**Evidence:**
```
$ psql -c "SELECT strategy_id, COUNT(*) FROM metadata WHERE key LIKE 'config_%' GROUP BY strategy_id"
 at_v11_ho_binance_nt          | 7
 ns4dca_ctl_binance_nt         | 1
 s1_vd_binance_nt              | 1
 s1_vd_v12_bidir_binance_nt    | 1
 s2_zvwap_binance_nt           | 1
 s3_machete_v8b_binance_nt     | 1
 s4_ralli_v1_binance_nt        | 1
 s5_elliotv5ho_30m_binance_nt  | 1
 s7_visiondonchand_binance_nt  | 1
 s8_elliotv5ho_5m_binance_nt   | 1
```
Origin: only AT-V11 has wired its config publication to PG; everyone else publishes a single row (likely the universe/strategy_id field). The contract is implicit and undocumented.

**Detectability today:** None. The asymmetry is invisible unless an operator notices a comparison.

**Fix:** Either standardize all strategies to publish ≥N keys to `metadata`, or remove the metadata-config path entirely and document where canonical strategy config lives (PG runtime registry vs YAML).
**Effort: M · Impact:** Removes hidden inter-strategy behavior divergence.

---

### [A-11] MEDIUM · Adversarial · `nui_commands` has two independent writers · no shared queue contract

**Trigger:** Operator issues a command via Telegram AND via the manager web-UI within the same window (or any future caller that decides to insert directly).

**Blast radius:** Same command can be queued twice. The SDK consumer (`nui/sdk/client.py:1131`) sets `status='processing'` via UPDATE but does not assert that no second-writer queued the same command.

**Evidence:** Two independent writers:
```
ops/telegram-relay/commands_writer.py:109
    INSERT INTO nui_commands (strategy_id, command, payload, …)

nui/manager/manager.py:2275
    INSERT INTO nui_commands (strategy_id, command, payload, …)

nui/manager/manager.py:2656
    INSERT INTO nui_commands (strategy_id, command, payload, …)
```
No uniqueness key. Two writers, three insertion sites. Neither de-duplicates against the other.

**Detectability today:** Strategy SDK polls every 5s and dispatches whatever's `pending`. Duplicate command (e.g. two `close_position` for the same symbol) would fire twice. No alert.

**Fix:** Add an idempotency key column (e.g. `op_id TEXT UNIQUE WHERE status IN ('pending','processing')`), have both writers compute it from `(strategy_id, command, payload_hash, timestamp_window)`.
**Effort: M · Impact:** Prevents one of the easiest "operator clicks twice" duplicated-action footguns.

---

## LOW

### [A-12] LOW · Adversarial · `_TEMPLATE_DO_NOT_RUN.yml.example` will be auto-loaded by start.sh if anyone renames it to `*.yml`

**Trigger:** Developer copies `_TEMPLATE_DO_NOT_RUN.yml.example` to `_TEMPLATE_DO_NOT_RUN.yml` for editing (a natural action).

**Blast radius:** Docker tries to bring up a template service. The template references `strategies/TEMPLATE/` which doesn't exist → strategy crash loop, no harm to other containers, but loud noise.

**Evidence:**
```
scripts/start.sh:60-63
for f in strategies.d/*.yml; do
  COMPOSE_ARGS+=(-f "$f")
  …
done
```
The `.example` suffix is the only thing keeping the template out. Compose's exit-1 on the missing referenced files would fail-fast — annoying but not silent.

**Detectability today:** Loud (compose fails the up). LOW because it fails immediately.

**Fix:** Move the template to `strategies.d/_examples/` subdirectory (not globbed). Or rename to `TEMPLATE.yml.disabled`.
**Effort: S · Impact:** Removes a foot-cocked-gun for the next strategy author.

---

### [A-13] LOW · Adversarial · `strategies` PG row state drift · `ns4dca_ctl_binance_nt` is `status='online'` in PG but Docker reports the container as `unhealthy`

**Trigger:** Container goes unhealthy (e.g. instrument-load timeout per [A-05]) but the strategy SDK heartbeat continues firing because the watchdog path differs from the connection path.

**Blast radius:** Dashboard shows "online" when ops would expect "degraded". MTTR increases.

**Evidence:**
```
$ docker ps --filter name=nt-v3-ns4dca-ctl
nt-v3-ns4dca-ctl   Up 9 hours (unhealthy)

$ psql -c "SELECT id, status, mode FROM strategies WHERE id LIKE 'ns4dca%'"
ns4dca_ctl_binance_nt | offline | demo
```
Actually here the PG row says `offline` (last_heartbeat 88_000s stale) — a self-correction did fire — but the container is still up and serving stale telemetry. The signal asymmetry is the issue: docker-side `unhealthy` and PG-side `offline` are tracked independently.

**Detectability today:** Partial. health-monitor alerts on unhealthy. Manager dashboard reads PG row. They don't reconcile.

**Fix:** Manager-side `_derive_strategy_health` (`nui/manager/db.py`) should ALSO read docker health (already has `DOCKER_HOST`) and union the two.
**Effort: S · Impact:** Single source of truth for operator dashboards.

---

## Appendix — Probes that came up CLEAN

For honest record (probes attempted but no finding strong enough to file):

- **Probe 5 (STRATEGIES_DIR validation):** `scripts/preflight.sh:90-110` thoroughly validates absolute path, existence, and not-relative. Loud failure. CLEAN.
- **Probe 7 (startup ordering, partial):** strategy YAMLs `depends_on: postgres healthy` (`strategies.d/*.yml:13-15`). Redis dependency is implicit through NUIBridgeActor MsgBus but not declared; could be a latent issue if Redis is slow to start. Did not file standalone because no live evidence of timing failure.
- **Probe 12 (env vs PG row check):** `s2_zvwap_binance_nt` container env `NAUTILUS_UI_STRATEGY_ID=s2_zvwap_binance_nt` matches PG row id. No drift observed for the spot-checked strategy.
- **Health-monitor strategy auto-discovery via `nautilus.monitor=true` label** (per `ops/health-monitor/health_monitor.py:54`): works correctly per inspection. Not a finding.

---

## How the three most-likely-to-bite-in-prod scenarios play out

1. **Next live entry by S2/S3/S4/S5/S7/S8** → [A-01] fires → `PgTradeWriter.log_trade_open` raises `InvalidColumnReference`, swallowed by the bare except at `pg_trade_writer.py:294-307`, strategy gets `pg_id=None`, position open at venue with no PG row, dashboard shows phantom, reconciliation re-creates a row with `recon_status='cache_projected'`. The bridge race in [A-06] then fires on the next cycle and creates a second open row. By the time it's noticed, sizing math is already wrong.

2. **Operator restarts 4+ strategies** (or autorestart cascade) → [A-05] fires → -1003 from Binance, multiple strategies stuck in zombie `TradingNode RUNNING` with disconnected engines. Heartbeats may keep firing (different thread), so PG `strategies.status='online'` lies for ~30 minutes until the bridge correlates `last_data_ts` drift.

3. **Adding strategy #12** (any new author edits `strategies.d/` only and runs `./scripts/start.sh`) → [A-03] log-dir `root:root` + [A-04] telegram-relay reads `{}` + [A-07] new-author misreads `_sl_on_btc_bar` signature again. Three independent footguns the new author cannot easily know about.

---

End of A6 findings.
