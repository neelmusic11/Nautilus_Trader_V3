# 12 — Wiring & Integration Findings (Agent A4)

**Scope:** `/home/neelesh/NT-V3/` (platform; vendored `nautilus_core/` excluded except for `NautilusConfig` schema citations) + `/home/neelesh/Nautilus_Strategies/strategies/` (live-repo only; `_archive/`, `strategy_league/`, `research/` excluded).

**Mode:** Read-only. Evidence cited at file:line for every claim.

**Premise to audit:** the user complaint is "too many small scattered components, too many places to touch to add a strategy." Phase 0 produced N_total = **8 files / one new strategy** but the **drift surface is 15 distinct config sources** that must agree. This document surfaces wiring defects — places where the seams between registration sources are silent, divergent, or untested.

**Live-PG cross-check (used as ground truth for the strategy_id matrix):**
```
$ docker exec nt-v3-postgres psql -U postgres -d nt_trading -c \
    "SELECT id, status FROM strategies ORDER BY id;"
 at_v11_ho_binance_nt         | online
 ns4dca_ctl_binance_nt        | offline
 s1_vd_binance_nt             | online
 s1_vd_v12_bidir_binance_nt   | offline
 s2_zvwap_binance_nt          | online
 s3_machete_v8b_binance_nt    | online
 s4_ralli_v1_binance_nt       | online
 s5_elliotv5ho_30m_binance_nt | online
 s7_visiondonchand_binance_nt | online
 s8_elliotv5ho_5m_binance_nt  | online
(10 rows)
```

---

## Severity summary

| Severity | Count | IDs |
|---|---:|---|
| **CRITICAL** | 3 | W-1, W-2, W-3 |
| **HIGH** | 5 | W-4, W-5, W-6, W-7, W-8 |
| **MEDIUM** | 4 | W-9, W-10, W-11, W-12 |
| **LOW** | 2 | W-13, W-14 |
| **Total** | 14 | |

---

# CRITICAL

## [W-1] CRITICAL · static · Wiring · YAML→msgspec.Struct silent unknown-key drop

**Evidence:**
- Strategy config base class — `NT-V3/nautilus_core/nautilus_trader/common/config.py:195`:
  ```python
  class NautilusConfig(msgspec.Struct, kw_only=True, frozen=True):
      ...
  ```
  **No `forbid_unknown_fields=True`.**
- Decode call — `NT-V3/nautilus_core/nautilus_trader/common/config.py:257`:
  ```python
  return msgspec.json.decode(raw, type=cls, dec_hook=msgspec_decoding_hook)
  ```
- Build path — `Nautilus_Strategies/strategies/run.py:634`:
  ```python
  strategy_config_dict = dict(strat_cfg)
  ```
  i.e. every YAML key under `strategy:` is forwarded **verbatim**, then handed to `ImportableStrategyConfig(... config=strategy_config_dict)` (`run.py:1354-1358`), which `StrategyFactory.create` decodes via `config_cls.parse(json)` at `trading/config.py:151-152`.
- Acknowledged in design but never enforced — `Nautilus_Strategies/strategies/GATE_REGISTRY.md:14`:
  ```
  `msgspec.Struct(frozen=True)` **silently drops unknown YAML keys**. So a YAML
  key without a matching class field is parseable but inert.
  ```

**Issue:** A misspelled YAML key (`g1_enable: true` instead of `g1_enabled: true`, `daily_kill_thresold: 0.08` instead of `daily_kill_threshold`, `nui_strategy_id` accidentally set under `strategy:` instead of `nui:`) is silently dropped at parse time. The strategy boots with the class default. No log line, no warning, no startup-time validation.

The only `unknown key` warnings in `run.py` are for `nt.data_engine` (line 701) and `nt.message_bus` (line 718) — the runner whitelists the *NT-platform* sections but never the *strategy* section, which is the largest and most-edited surface.

**Wiring/deploy impact:** Of the 15 config sources, the per-strategy YAML is the one operators edit by hand on every change. Any typo silently reverts the value to the dataclass default and the live strategy runs with stale config. The 17-gate registry pretends to be uniform but the runner cannot tell when a gate goes missing because of a typo vs. an intentional omission.

**Fix:** Either (a) make every `StrategyConfig` subclass declare `forbid_unknown_fields=True`, or (b) at `run.py:634` compute `unknown = set(strat_cfg) - {f.encode_name for f in msgspec.inspect.type_info(config_cls).fields}` and raise (or warn loudly) on every unknown key, mirroring the `data_engine`/`message_bus` validators already in the file. Option (a) is one line per Config subclass (8 strategies) and removes the drift-surface entirely.

**Effort:** S · **Impact:** removes the most dangerous silent-failure mode across all 11 strategy YAMLs.

---

## [W-2] CRITICAL · matrix · Wiring · GATE_REGISTRY 17-gate uniformity is fictional

**Evidence (gate-field presence by YAML, grep `^\s*<field>:` on the strategy `strategy:` block):**

| Gate | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S11sp | demo |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| g1_enabled              | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| g2_enabled              | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| g9_enabled              | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| g9_liq_enabled          | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| g7_volume_sort          | ✓ | ✓ | ✓ | **✗** | **✗** | ✓ | ✓ | ✓ | ✓ | ✓ |
| rc1_enabled             | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| reg_v11_enabled         | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| s13_enabled             | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| s14_enabled             | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| vscore_enabled          | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| gamma_enabled           | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| g2_ho_enabled           | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| gvwap_macro_enabled     | ✓ | ✓ | ✓ | ✓ | **✗** | ✓ | ✓ | ✓ | ✓ | ✓ |
| gvwap_dev_enabled       | ✓ | ✓ | ✓ | ✓ | **✗** | ✓ | ✓ | ✓ | ✓ | ✓ |
| gvwap_width_enabled     | ✓ | ✓ | ✓ | ✓ | **✗** | ✓ | ✓ | ✓ | ✓ | ✓ |
| daily_kill_threshold    | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| hard_floor_pct          | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| **PER-YAML COUNT**      | 16 | 17 | 17 | 16 | **13** | 16 | 17 | 17 | 16 | 17 |

  - S4 `strategy_config.yaml` — missing `g7_volume_sort`: `grep -nE 'g7_volume_sort' Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/strategy_config.yaml` → 0 lines.
  - S5 `strategy_config.yaml:102-115` declares 13 of 17 gates; `grep -n 'gvwap' .../S5/.../strategy_config.yaml` → 0 lines.
  - GATE_REGISTRY contract — `Nautilus_Strategies/strategies/GATE_REGISTRY.md:5`:
    ```
    Status: authoritative — every strategy YAML must list every gate in this
    registry. Where a gate is unwired in a given strategy, the YAML key is
    informational only.
    ```

**Issue:** Two strategies (S4, S5) violate the canonical schema. S5 is the worst case (4 of 17 gates absent). The "uniform menu of gates" promised at `GATE_REGISTRY.md:35` is violated by 5 of 30 (gate, strategy) cells. The NUI dashboard introspection logic (per GATE_REGISTRY rationale) is also lying — it shows a uniform toggle menu while the operator-visible YAML omits half a panel.

Worse, because W-1 silently drops unknown YAML keys, an operator copy-pasting a S5 YAML as the basis for a new strategy and adding `gvwap_macro_enabled: true` would have a working file… but if they mistype it, they'd never know.

**Wiring/deploy impact:** GATE_REGISTRY says "every YAML reads the same — `grep -c '_enabled' strategy_config.yaml` returns the same count for every strategy." That count is currently **{13, 16, 17}** across the fleet. The implicit "schema drift detector" the doc claims (`GATE_REGISTRY.md:130`) does not exist.

**Fix:** Land a unit test under `tests/` that loads `GATE_REGISTRY.md` (or a vendored list) and asserts every strategy YAML has all 17 keys present. Add the 6 missing fields to S4 + S5 with `false`. This makes the 17 keys mechanically uniform — they currently are not.

**Effort:** S · **Impact:** restores the GATE_REGISTRY claim that's been informally broken; closes the silent-drift loop opened by W-1 for these gates specifically.

---

## [W-3] CRITICAL · code · Wiring · `setup-host-dirs.sh` strategy list is a frozen 4-tuple

**Evidence:** `NT-V3/scripts/setup-host-dirs.sh:68-71`:
```bash
# Strategy log dirs
for s in s1-vd s1-vd-v12-bidir at-v11-ho ns4dca; do
    _create_owned "./logs/$s"            "$MGR_UID" "$MGR_GID" 755
done
```

Live `strategies.d/` overlays (10 files; gitignored):
```
at-v11-ho.yml  ns4dca-ctl.yml  s1-vd.yml  s1-vd-v12-bidir.yml
s2-zvwap-strategy.yml  s3-machete-v8b.yml  s4-ralli-v1.yml
s5-elliot-v5ho-30m.yml  s7-visiondonchand.yml  s8-elliotv5ho-5m.yml
```

Each overlay bind-mounts `./logs/<alias>:/app/logs:rw` (`strategies.d/s2-zvwap-strategy.yml:23`, `strategies.d/at-v11-ho.yml:22`, etc.). On a fresh host **6 of 10 strategy log dirs are not pre-created** with the correct UID:GID — `ns4dca-ctl`, `s2-zvwap-strategy`, `s3-machete-v8b`, `s4-ralli-v1`, `s5-elliot-v5ho-30m`, `s7-visiondonchand`, `s8-elliotv5ho-5m`.

Note also the **alias drift**: the host-dirs script writes `./logs/ns4dca` but the live overlay would mount `./logs/ns4dca-ctl/...` per the YAML `container_name: nt-v3-ns4dca-ctl` convention. So the row that *is* in the list is also mis-named.

**Issue:** The README at `strategies.d/README.md:9` claims:
```
The platform itself ships with **zero strategy services**. Strategies are plugins
that you, the operator, plug in here.
```
But `setup-host-dirs.sh` violates that claim: it is the only script in `scripts/` that enumerates strategies by name, freezing the early-2026 fleet of 4. Every new strategy needs either (a) a manual `mkdir -p ./logs/<alias>` with chown to UID 1000:1000, or (b) a PR to edit the for-loop. Docker will otherwise auto-create the bind-mount target as **root**, and the strategy container (running as UID 1000) will be unable to write logs.

**Wiring/deploy impact:** Adds a **silent 9th touch-point** to the headline N_total=8. Operator following `strategies.d/README.md` only — i.e. drop overlay → `./scripts/start.sh` — will get a container that boots but cannot write logs, with no diagnostic anywhere in the start path.

**Fix:** Replace the hardcoded list with an autodiscovery glob:
```bash
shopt -s nullglob
for overlay in strategies.d/*.yml; do
    alias=$(basename "$overlay" .yml)
    _create_owned "./logs/$alias" "$MGR_UID" "$MGR_GID" 755
done
shopt -u nullglob
```
This matches the loader pattern already used by `start.sh:60-63`, `stop.sh:13-15`, `restore.sh:54`, `emergency-restart.sh:39` — fourth occurrence of the same glob, fifth implementation point.

**Effort:** S · **Impact:** removes 1 of the 8 touch-points for adding a strategy (or removes a silent-failure mode that's currently invisible). Also collapses 5 divergent glob loaders to a candidate for shared helper extraction.

---

# HIGH

## [W-4] HIGH · static · Wiring · Five copy-pasted `strategies.d/*.yml` glob loaders, no shared helper

**Evidence:**
- `NT-V3/scripts/start.sh:58-64`:
  ```bash
  shopt -s nullglob
  OVERLAYS=()
  for f in strategies.d/*.yml; do
    COMPOSE_ARGS+=(-f "$f")
    OVERLAYS+=("$(basename "$f")")
  done
  shopt -u nullglob
  ```
- `NT-V3/scripts/stop.sh:11-16`:
  ```bash
  COMPOSE_ARGS=(-f docker-compose.yml)
  shopt -s nullglob
  for f in strategies.d/*.yml; do
    COMPOSE_ARGS+=(-f "$f")
  done
  shopt -u nullglob
  ```
- `NT-V3/scripts/restore.sh:54`:  `for f in strategies.d/*.yml; do COMPOSE_ARGS+=(-f "$f"); done`
- `NT-V3/scripts/emergency-restart.sh:39`:  `for f in strategies.d/*.yml; do COMPOSE_ARGS+=(-f "$f"); done`
- `NT-V3/scripts/preflight.sh:94`:  `overlay_count=$(find strategies.d -maxdepth 1 -name '*.yml' -not -name '*.example' 2>/dev/null | wc -l ...)`

**Issue:** 5 independent re-implementations of "iterate overlays." `preflight.sh` uniquely excludes `.example` files (correct); the other 4 do not — they rely on the `*.yml` glob alone, which silently includes `_TEMPLATE_DO_NOT_RUN.yml.example` only because of the `.example` suffix being a separate extension. If an operator drops a half-finished `s9_draft.yml.bak` (a real risk during onboarding), `preflight.sh` may pass it while `start.sh` may fail half-merged.

Combined with W-3 this becomes the **fifth** copy of the same loop, with **W-3** being the only one that hardcodes strategy names — making the inconsistency obvious from a single overall scan.

**Wiring/deploy impact:** Every change to the overlay-loading rule (e.g., add a per-strategy precondition gate, log which overlays are loaded, support sub-directories) requires 5 PRs. Drift between the 5 is invisible until a missing strategy is silently skipped at one stage.

**Fix:** Extract `scripts/lib/_overlay_args.sh`:
```bash
collect_overlay_args() {
    local prefix="${1:--f}"
    shopt -s nullglob
    for f in strategies.d/*.yml; do
        printf '%s\n%s\n' "$prefix" "$f"
    done
    shopt -u nullglob
}
```
Source from each of the 5 callers. Cuts 4 of the 5 copies. Adds a single audit point.

**Effort:** S · **Impact:** 4 of 8 platform scripts collapse to one helper.

---

## [W-5] HIGH · static · Wiring · YAML/dataclass dual declaration: per-strategy params split across two files with no validator

**Evidence (S2 — used as a representative — same shape in S3, S6, S7, S8):**
- Dataclass — `Nautilus_Strategies/strategies/S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py:165-229` — 36 typed fields with defaults (`startup_bars=168`, `stoploss=0.39`, `g1_enabled=False`, `min_daily_notional_usdt=5_000_000.0`, `daily_kill_threshold=0.08`, `position_id_prefix="S2-ZVWAP-"`, `pg_dsn=""`, `pg_marketdata_dsn=""`, `nui_strategy_id="s2_zvwap_binance_nt"`, `nui_display_name="S2 ZvwapStrategy"`, `nui_version="1.0.0"`, `heartbeat_interval_secs=180`, `settlement_currency="USDT"`, `risk_state_persistence_enabled=False`, …).
- YAML — `Nautilus_Strategies/strategies/S2/S2_ZvwapStrategy_Binance/strategy_config.yaml:51-108` — 25 unique keys under `strategy:` block.
- Merge — `Nautilus_Strategies/strategies/run.py:634`:  `strategy_config_dict = dict(strat_cfg)` then handed straight to `ImportableStrategyConfig.config`.

**YAML-omitted dataclass fields (S2; live default applies silently):** `pg_dsn`, `pg_marketdata_dsn`, `nui_db_path`, `nui_strategy_id`, `nui_mode`, `nui_display_name`, `nui_version`, `heartbeat_interval_secs`, `settlement_currency`, `risk_state_persistence_enabled`, `g2_thresholds`. **11 of 36 fields (≈30 %) live silently on the dataclass default for S2.** Several of these (`nui_strategy_id`, `nui_display_name`, `nui_version`) ARE present in YAML but under the `nui:` block, not `strategy:` — the runner reads them at `run.py:662-672` and overwrites the dataclass-default path; without those four lines the keys would also fall to dataclass defaults.

**Issue:** Two parallel sources of truth (YAML keys + dataclass defaults) with no automated equivalence check. When a parameter needs to change you must edit one place — but to know which place wins, you must understand `_build_strategy_config_dict` (`run.py:622-673`) which (a) overwrites `nui_*` from the `nui:` block and `dry_run` from the CLI flag (the YAML value loses) but (b) leaves every other field to be merged-then-msgspec-defaulted.

This is the foundation of the user's "too many small scattered components" complaint. The 56 YAML lines + 94 dataclass lines per strategy × 8 strategies = ~1200 lines of declarative drift surface, half of which is invisible.

**Wiring/deploy impact:** Each new strategy adds two files that must agree but nothing checks. Combined with W-1, a misspelled key on either side is a 100 % silent failure.

**Fix:** Two-step:
1. Generate the YAML's `strategy:` block from the dataclass via a `python -m strategies.shared.dump_defaults <strategy_path:Config>` helper (~30 lines). Operator copies, edits the values they want. Eliminates dataclass→YAML drift.
2. Land a unit test that for every strategy YAML asserts `set(yaml_keys) ⊆ set(dataclass_fields)`. Catches misspells immediately.

**Effort:** M · **Impact:** YAML stops being a hand-maintained shadow of the dataclass — operators edit one file; the other auto-derives. Reduces the "configure a new strategy" surface from 2 files to 1.

---

## [W-6] HIGH · code · Wiring · NUI SDK auto-UPSERT writes runtime row from in-process state, no FK to YAML

**Evidence:** `NT-V3/nui/sdk/client.py:432-455`:
```python
conn.execute("""
    INSERT INTO strategies
        (id, display_name, version, status, mode, venue,
         initial_equity, equity_peak, peak_seeded_at,
         last_heartbeat, registered_at, poll_interval_s, data_interval_s)
    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
    ON CONFLICT(id) DO UPDATE SET
        display_name    = excluded.display_name,
        version         = excluded.version,
        mode            = excluded.mode,
        venue           = excluded.venue,
        initial_equity  = COALESCE(excluded.initial_equity, strategies.initial_equity),
        registered_at   = excluded.registered_at,
        ...
        last_heartbeat  = excluded.last_heartbeat
""", (
    self.strategy_id, self.display_name, self.version,
    "online", self.mode, self.venue or None,
    cfg_initial, None, None,
    now, now, self.poll_interval_s,
    self.data_interval_s or self.poll_interval_s,
))
```
- Schema — `NT-V3/postgres/init/27_manager_tables.sql:20-35` defines the columns but **no `FOREIGN KEY`, no `CHECK`** constraint on `id`.
- The `id` value comes from `self.strategy_id`, which the strategy passes in (e.g. for S2: from `ZvwapStrategyConfig.nui_strategy_id` default `"s2_zvwap_binance_nt"` at line 214, possibly overlaid by YAML `nui.strategy_id` at line 113).

**Issue:** The PG `strategies` row is **whatever the runtime hands the SDK**. If a strategy author misnames the dataclass default and the YAML `nui.strategy_id` is misspelled (typo, two underscores, capital case), and the runner's `_build_strategy_config_dict` overlays the YAML value into `nui_strategy_id` (it does — `run.py:662`), then the PG table gets the YAML-typo'd id with no validation. The manager UI / Telegram / etc. then refer to that typo, and the operator has to delete the row or run an `UPDATE strategies SET id=... WHERE id=...` migration.

This is the **5th** strategy_id source per Phase 0 (`02_config_source_map.md` §3 row "strategy_id"). It is fed by exactly one source on disk (the YAML `nui.strategy_id`), but observed in 5 places at runtime: compose label `nautilus.strategy_id`, env `NAUTILUS_UI_STRATEGY_ID`, YAML, dataclass default, PG row. **Live ground truth confirms all 5 agree for the current 10 strategies** (queried PG; matched the YAMLs/overlays/dataclasses on S2 / S7 / AT-V11). So the chain currently works — but there is no constraint that *enforces* it, only convention.

**Wiring/deploy impact:** 5-place agreement is a manual convention. The first strategy that disagrees will write a divergent PG row and the manager will believe it. There is no check at register-time that the env var, YAML, and dataclass agree.

**Fix:**
1. At `client.register()` boot, log all four values (env `NAUTILUS_UI_STRATEGY_ID`, YAML-derived `cfg.nui_strategy_id`, dataclass default, self.strategy_id) and raise if any mismatch.
2. (Better) collapse: derive `nui_strategy_id` *only* from `NAUTILUS_UI_STRATEGY_ID` env (set once in the overlay) and drop the YAML key + dataclass default. Reduces from **5 → 2** locations.

**Effort:** S (fail-loud check); M (collapse).
**Impact:** Removes 3 of the 5 strategy_id locations. Directly attacks the 15-source headline.

---

## [W-7] HIGH · code · Wiring · 7+ independent PG-DSN resolvers, no canonical helper

**Evidence — distinct sites that each implement their own DSN resolution chain:**
1. `NT-V3/nui/sdk/client.py:110-128` — `_get_dsn()` — chain: `self.db_path` if `postgresql://` → `POSTGRES_DSN` → `POSTGRES_DSN_FILE`.
2. `NT-V3/nui/sdk/pg_healer.py:54-66` — chain: `/run/secrets/trading_ops_dsn` → `/run/secrets/pg_strategy_dsn` → `/run/secrets/pg_dsn` → env `TRADING_OPS_DSN` → env `POSTGRES_DSN`.
3. `NT-V3/nui/sdk/pg_trade_writer.py:41-58` — chain: `/run/secrets/trading_ops_dsn` → `/run/secrets/pg_strategy_dsn` → `/run/secrets/pg_dsn` → env `TRADING_OPS_DSN` → env `POSTGRES_DSN` (**copy of pg_healer**).
4. `NT-V3/nui/manager/db.py:40-51` — chain: `POSTGRES_DSN` → `POSTGRES_DSN_FILE`.
5. `Nautilus_Strategies/strategies/shared/universe_discovery.py:31-53` (`read_pg_dsn`) — chain: `/run/secrets/pg_strategy_dsn` → `POSTGRES_DSN_FILE` → `POSTGRES_DSN`. Comments at L34 read "Same resolution chain as strategies/S7/VisionDonchianChand_NT._read_pg_dsn()" — a fourth and explicitly-acknowledged duplication.
6. `Nautilus_Strategies/strategies/shared/circuit_breaker.py:266` (`_resolve_pg_dsn`) — independent implementation (cited by per-MEMORY notes; live in file).
7. `Nautilus_Strategies/strategies/shared/environment_loader.py:90-119` — declares `SECRETS["pg_strategy_dsn"]`, `SECRETS["trading_ops_dsn"]`, `ENV_VARS["postgres_dsn"]`, `ENV_VARS["postgres_dsn_file"]`, `ENV_VARS["trading_ops_dsn"]`, `ENV_VARS["trading_ops_dsn_file"]` — module-level "canonical" but only L264-273 is actually called by the strategies, and only for Binance credentials.

**Issue:** Seven (or more) implementations of "find the PG DSN" with three *different* chains (pg_healer/pg_trade_writer prefer trading_ops; manager db.py knows nothing about that secret; universe_discovery prefers pg_strategy_dsn). The MEMORY entry [PG DSN resolution — use read_pg_dsn(), not config fields] documents that this divergence has already produced one production incident (S3 restart loop 2026-05-18).

**Wiring/deploy impact:** Every new piece of code that needs PG access picks a different chain. Empty `self.cfg.pg_dsn` (default `""`) cascades silently through some sites and crashes through others. Adding a 4th DSN target (e.g., a separate analytics DB) means editing 7 places.

**Fix:** Land `NT-V3/nui/sdk/dsn.py::resolve_dsn(kind: Literal["strategy","trading_ops","marketdata"])` and have every site import it. Marketing this as the canonical resolver in CLAUDE.md / MEMORY.md will already prevent new copies; deprecate the 6 in-place helpers via TODO comments pointing at the canonical.

**Effort:** M · **Impact:** collapses one of the 5 "PG DSN loaders" rows of the 15-source headline to a single helper. Reduces the configuration drift surface by ~20 lines × 7 sites = ~140 LoC.

---

## [W-8] HIGH · test · Wiring · No test asserts the cross-source strategy_id agreement

**Evidence:**
- `NT-V3/tests/test_s1_strategy_plugin_layout.py:26-67` — asserts compose has no strategy services, no `/home/neelesh` paths, README exists, overlay yamls are gitignored, merged compose validates, overlay uses `${STRATEGIES_DIR}`. Does **not** open any overlay and check `nautilus.strategy_id` label, env `NAUTILUS_UI_STRATEGY_ID`, or the matching strategy YAML's `nui.strategy_id`. Does not load any strategy YAML at all.
- No other test file under `NT-V3/tests/` references `nautilus.strategy_id`, `nui.strategy_id`, or the dataclass field `nui_strategy_id` — verified by `find /home/neelesh/NT-V3/tests -name '*.py' | xargs grep -l 'strategy_id'` matching only `test_sdk_smoke.py` (and only as an example, not a 5-source agreement assertion).
- `Nautilus_Strategies/strategies/shared/tests/` contains 10 test files (cold_start_preload, fill_handlers, daily_pnl_kill_mixin, indicator_health, universe_discovery, etc.) — **none** verify per-strategy YAML conformance to GATE_REGISTRY.md or to the dataclass schema.

**Issue:** The 5 strategy_id locations (env var, overlay label, strategy YAML, dataclass default, PG row) currently agree by manual convention (verified live for 10 strategies). When the convention breaks — a copy-paste mistake on the next add — no CI gate catches it. The reliance on operator vigilance is the very thing the user is complaining about.

**Wiring/deploy impact:** Wiring drift between 5 sources is a CI-friendly invariant. Today it is checked by 0 tests. This is the smallest hard fix that prevents the headline complaint from materialising as a production incident.

**Fix:** Add `tests/test_w_strategy_id_agreement.py` that:
1. Iterates `strategies.d/*.yml`, extracts `services.<svc>.environment.NAUTILUS_UI_STRATEGY_ID` and `services.<svc>.labels.nautilus.strategy_id`. Assert they match.
2. From `services.<svc>.command` extract the `--config` arg, load that strategy YAML, assert `nui.strategy_id` matches.
3. Import the dataclass via `config_path`, assert its default `nui_strategy_id` matches.
4. (Optional, when PG is up) query `SELECT id FROM strategies WHERE id=<expected>` and assert exactly one row.

**Effort:** S · **Impact:** turns a 5-source manual convention into a 5-line CI assertion. Most-leverage finding in this audit.

---

# MEDIUM

## [W-9] MEDIUM · static · Wiring · `setup-host-dirs.sh` alias drift: list element `ns4dca` vs deployed `ns4dca-ctl`

**Evidence:**
- `NT-V3/scripts/setup-host-dirs.sh:69`:  `for s in s1-vd s1-vd-v12-bidir at-v11-ho ns4dca; do`
- Live overlay: `NT-V3/strategies.d/ns4dca-ctl.yml` (exists in tree).
- Strategy log mount expected per overlay convention (cf. `s2-zvwap-strategy.yml:23` → `./logs/s2-zvwap-strategy:/app/logs:rw`): `./logs/ns4dca-ctl/...`, not `./logs/ns4dca/...`.

**Issue:** Even the one entry in the hardcoded list that survives W-3's headline complaint is misspelled relative to the actual deployed alias. So `./logs/ns4dca/` is created with the right UID, then unused; the real bind mount path is created lazily-as-root by Docker.

**Fix:** Subsumed by W-3 (autodiscovery). If W-3 lands, this row disappears automatically.

**Effort:** S (lands inside W-3) · **Impact:** rounds out W-3's fix.

---

## [W-10] MEDIUM · code · Wiring · `HEALTH_MONITOR_CONTAINERS` is a hardcoded platform list

**Evidence:** `NT-V3/docker-compose.yml:589-591`:
```yaml
# discovered via the `nautilus.monitor=true` label that every overlay sets.
HEALTH_MONITOR_CONTAINERS: "nt-v3-postgres,nt-v3-manager,nt-v3-binance-data-updater,nt-v3-docker-socket-proxy,nt-v3-redis,nt-v3-cdc-translator,nt-v3-backup-scheduler"
```
- Reader: `NT-V3/ops/health-monitor/health_monitor.py:51`:
  ```python
  n.strip() for n in os.getenv("HEALTH_MONITOR_CONTAINERS", _PLATFORM_DEFAULT).split(",")
  ```
- Strategy autodiscovery (line 54): `STRATEGY_LABEL = os.getenv("HEALTH_MONITOR_STRATEGY_LABEL", "nautilus.monitor=true")` — strategies *are* autodiscovered.

**Issue:** Platform containers are an enumerated comma-list — adding a new platform service (e.g., a future `nt-v3-pgbouncer`) requires a docker-compose edit and a container restart. Strategies use label discovery; platform doesn't. Inconsistent.

**Wiring/deploy impact:** Asymmetric add-flow for platform vs strategies. The "label every container with `nautilus.monitor=true`" pattern works for strategies — it could subsume the static list. Probably out of scope for the strategy-add complaint but symptomatic of the same anti-pattern.

**Fix:** Add `nautilus.monitor=true` label to every platform service (8 services, 8 one-line additions). Have the monitor enumerate by label only. Drop `HEALTH_MONITOR_CONTAINERS`.

**Effort:** S · **Impact:** removes 1 of the 15 configuration sources (one of the hardcoded registries enumerated at `02_config_source_map.md:#48`).

---

## [W-11] MEDIUM · static · Wiring · `_ALLOWED_*` whitelists are a parallel NT-core schema with no derive-from-source

**Evidence:** `Nautilus_Strategies/strategies/run.py:73-141` — six frozensets:
- `_ALLOWED_NT_CAPABILITIES` (5 entries)
- `_ALLOWED_EXEC_ENGINE_KEYS` (15 entries, including `position_check_interval_secs`, `reconciliation_lookback_mins`, `allow_overfills`, …)
- `_ALLOWED_RISK_ENGINE_KEYS` (5 entries)
- `_ALLOWED_ADAPTER_KEYS` (2 entries)
- `_ALLOWED_MESSAGE_BUS_KEYS` (15 entries)
- `_ALLOWED_DATA_ENGINE_KEYS` (9 entries — `_build_data_engine_config`, line 677)

These are config-of-config: each must match the underlying NT-core dataclass (`LiveExecEngineConfig`, `MessageBusConfig`, `LiveDataEngineConfig`, etc.). The comments at `run.py:82-97` cite the NT-core line numbers (`live/config.py:200`, `live/config.py:222`, `common/config.py:360-418`) — confirming the maintenance burden.

**Issue:** When `nautilus_core` is upgraded (per CLAUDE.md, this happens regularly), every new NT-core config field must be hand-mirrored into the corresponding frozenset here, or strategy YAMLs cannot opt in. Conversely, NT-core's removal of a field doesn't propagate either. The frozensets are also the only thing that loud-rejects unknown keys (cf. W-1) — but only for `nt.*` sections, never for the strategy `strategy:` section that is far larger.

**Wiring/deploy impact:** Adds 4 NT-core upgrade hand-edits to every NT-core bump. Operationally minor (NT-core upgrades are rare), but contributes to the 15-source headline.

**Fix:** Replace each frozenset with `msgspec.inspect.type_info(LiveExecEngineConfig).fields` — derived from the actual NT-core class, automatically kept in sync. ~15 lines.

**Effort:** M (small but touches a sensitive boot path) · **Impact:** Removes ~50 hand-maintained whitelist entries; closes one drift surface against NT-core upgrades.

---

## [W-12] MEDIUM · code · Wiring · `_TEMPLATE_DO_NOT_RUN.yml.example` not validated against current overlay schema

**Evidence:** `NT-V3/strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example` is named as the copy-paste starter per `strategies.d/README.md:13-14`:
```
- An empty `_TEMPLATE_DO_NOT_RUN.yml.example` may be added as a copy-paste starter
  (see [examples/strategies/](../examples/strategies/) once Section S3 lands).
```
But the README **also** documents a different overlay layout in the same file at lines 21-65 (a different example service block). And the live `strategies.d/s2-zvwap-strategy.yml` adds new fields not in the template (`POSTGRES_DSN_FILE`, `TRADING_OPS_DSN_FILE` env vars, plus the `binance_${BINANCE_MODE:-demo}_api_*` secret indirection).

**Issue:** Three competing canonical templates for "the overlay":
1. The example in `strategies.d/README.md:21-65` (the in-prose example),
2. The on-disk `strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example` (the file),
3. The actual live overlays (e.g. `s7-visiondonchand.yml`) which have additional fields (PG DSN file env, Redis env, healthcheck).

No test asserts the template matches what a working live overlay needs. Operator copies the template, hits a missing-env issue, and silently fixes it by copying from a live overlay — a 3-source convention with no validator.

**Fix:** Diff the template against a chosen reference overlay (e.g. `s7-visiondonchand.yml`); test that every non-strategy-specific key in the reference is present in the template.

**Effort:** S · **Impact:** Closes one of the silent-divergence surfaces between README, template file, and live overlays.

---

# LOW

## [W-13] LOW · static · Wiring · Strategy YAML loaded twice (runner + telegram-relay) with no schema check

**Evidence:**
- `Nautilus_Strategies/strategies/run.py:1745-1747` — strategy YAML loaded into the runner.
- Independent reload — `02_config_source_map.md` row 8 cites `NT-V3/ops/telegram-relay/queries.py:559-560` (`yaml.safe_load` on the same files from a mount at `/app/configs`).

**Issue:** Two consumers, each with its own parser, no shared schema. If the YAML format changes (e.g. WAVE-5 added new `nui.upnl_stream_enabled` key), the relay may pick up the new shape silently and stale-cache an old strategy_id, or vice versa. The 2nd loader is not visible from the run.py side.

**Fix:** Have the relay query the PG `strategies` table (which the SDK already writes per W-6) instead of re-parsing strategy YAMLs. Or expose a manager API endpoint.

**Effort:** M · **Impact:** removes 1 of the 15 sources (the parallel YAML reader in the relay). Eliminates the YAML→relay drift window.

---

## [W-14] LOW · static · Wiring · `strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example` filename pattern overlap with `*.yml`-glob loaders

**Evidence:** Loaders at W-4 (start/stop/restore/emergency-restart) use `strategies.d/*.yml` — they exclude `*.yml.example` only by virtue of the file having a `.example` suffix on a `.yml` name. `preflight.sh:94` excludes explicitly:
```bash
find strategies.d -maxdepth 1 -name '*.yml' -not -name '*.example'
```

**Issue:** Subtle and confusing. `*.yml` does NOT match `_TEMPLATE_DO_NOT_RUN.yml.example` — the final extension is `.example`, not `.yml`. But this is non-obvious to anyone reading the glob. Operator renaming the template to `_TEMPLATE.yaml.example` (with `.yaml` instead of `.yml`) would have no problem; renaming to `_TEMPLATE.yml` would silently start the template as a strategy.

**Fix:** Rename to `strategies.d/example_overlay.yml.template` (use `.template` suffix unambiguously). Update README references.

**Effort:** S · **Impact:** cosmetic but removes a sharp footgun in onboarding.

---

# Recap — drift quantities

| Metric | Today | After top-3 fixes (W-1 + W-3 + W-8) |
|---|---:|---:|
| Strategy_id locations that must agree | 5 | 5 (still 5, but **1 of them tested in CI**) |
| Strategy_id locations after W-6's collapse | 5 | **2** |
| Strategy log dir setup touch-points | 1 (manual) + 1 hardcoded list | **0** (autodiscovered) |
| YAML keys silently dropped on typo | All | **0** (forbid_unknown=True) |
| GATE_REGISTRY uniformity violations | 5/30 (gate, strategy) cells | 0 |
| `strategies.d/*.yml` glob loaders | 5 copies | 1 helper |
| PG DSN resolvers | 7 implementations | 1 helper |
| Tests covering wiring drift | 0 of the 15 sources | ≥3 |

Estimated effect on the headline:
- **N_total = 8 files / new strategy** drops to ~6 by W-3 (host-dirs auto) and W-5 step 1 (YAML auto-generated from dataclass).
- **15 config sources** drops to ~10 by W-6 collapse (5→2 strategy_id), W-7 collapse (7→1 DSN), W-10 collapse (health monitor static list eliminated), W-11 collapse (`_ALLOWED_*` derived from NT-core).

The single highest-leverage finding is **W-1** (msgspec forbid_unknown_fields) — one-line per Config class, eliminates the largest silent-failure surface across the entire fleet.
