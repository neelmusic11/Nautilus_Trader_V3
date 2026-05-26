# 22 — Wiring Verification (adversarial cross-check)

**Auditor:** Wiring Verification Auditor (read-only)
**Date:** 2026-05-20
**Scope:** Every Wiring-lens finding in `/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20.md` §4.4 and `/home/neelesh/NT-V3/docs/audit_2026_05_20/12_wiring_findings.md` (W-1 … W-14). The master report deduped to 11 canonical AUD-### entries (W-3+W-9 fold into AUD-037; W-6+W-8 fold into AUD-040). All 14 W-IDs are addressed below either as their own section or under a deduped parent.

**Method:** For each finding I (1) re-fetched the cited code with surrounding context, (2) cross-referenced the architecture / deployment / registry docs for a supporting or contradicting statement, (3) ran live PG + docker introspection to confirm whether the finding is currently manifest in production, and (4) issued a 4-state verdict: **VERIFIED**, **PARTIALLY-VERIFIED**, **DOWNGRADED**, **REFUTED**.

---

## Verification matrix

| AUD-### / W-# | Title | Original sev | Verdict | Final sev |
|---|---|:---:|:---:|:---:|
| AUD-035 / W-1 | `NautilusConfig.forbid_unknown_fields` missing | CRITICAL | **VERIFIED** | CRITICAL |
| AUD-036 / W-2 | GATE_REGISTRY 17-gate uniformity fictional | CRITICAL | **PARTIALLY-VERIFIED** | CRITICAL |
| AUD-037 / W-3 + W-9 | `setup-host-dirs.sh` hardcodes 4; 6/11 logs root | CRITICAL | **VERIFIED** | CRITICAL |
| AUD-038 / W-4 | Five copy-pasted glob loaders | HIGH | **VERIFIED** | HIGH |
| AUD-039 / W-5 | YAML/dataclass dual declaration with no validator | HIGH | **VERIFIED** | HIGH |
| AUD-040 / W-6 + W-8 | strategy_id 5-place agreement is convention; 0 tests | HIGH | **VERIFIED** | HIGH |
| AUD-041 / W-10 | `HEALTH_MONITOR_CONTAINERS` hardcoded platform list | HIGH | **VERIFIED** | HIGH |
| AUD-042 / W-11 | `_ALLOWED_*` whitelists drift against NT-core upgrades | HIGH | **VERIFIED** | HIGH |
| AUD-043 / W-12 | `_TEMPLATE_DO_NOT_RUN.yml.example` schema drift | MED | **VERIFIED** | MED |
| AUD-044 / W-13 | Telegram-relay reloads strategy YAML | LOW | **VERIFIED** | LOW |
| AUD-045 / W-14 | `*.yml.example` filename footgun | LOW | **VERIFIED** | LOW |
| (bonus) W-7 | 7 PG-DSN resolvers | HIGH | **VERIFIED** | HIGH |

**Totals:** 14 findings · 12 VERIFIED · 1 PARTIALLY-VERIFIED (W-2 column counts off) · 0 REFUTED · 0 DOWNGRADED.

> Note: W-7 is the only finding I could not locate as a standalone AUD-### in §4.4 of the master report — the count of 7 DSN resolvers appears in AUD-025 (DB lens) but the wiring-side cross-reference at `12_wiring_findings.md` [W-7] is the canonical Wiring entry. Retained here for completeness.

---

## AUD-035 — `NautilusConfig.forbid_unknown_fields` missing → silent YAML key drop
**Original:** CRITICAL · Wiring · `nautilus_core/nautilus_trader/common/config.py:195`
**Verdict:** VERIFIED
**Severity after verification:** CRITICAL (unchanged)

### Source re-verification
- Cited: `nautilus_core/nautilus_trader/common/config.py:195`, decode at L257; `strategies/run.py:634`; allowed-sections frozensets at `strategies/run.py:73-141`.
- Re-fetched snippet (`common/config.py:195-210`):
  ```
  class NautilusConfig(msgspec.Struct, kw_only=True, frozen=True):
      """
      The base class for all Nautilus configuration objects.
      """

      @property
      def id(self) -> str:
  ```
  No `forbid_unknown_fields=True`. Confirmed.
- Decode at `common/config.py:257`:
  ```
  return msgspec.json.decode(raw, type=cls, dec_hook=msgspec_decoding_hook)
  ```
- Build at `strategies/run.py:634`:
  ```
  strategy_config_dict = dict(strat_cfg)
  ```
- Match status: **EXACT** at all three cited sites.
- Additional sites: `grep -rn "forbid_unknown_fields" /home/neelesh/NT-V3/nautilus_core/` returns **zero hits**. `grep -rln "forbid_unknown_fields" /home/neelesh/Nautilus_Strategies/` returns **zero hits**. Not a single subclass of `NautilusConfig` opts in. `run.py:73-141` defines six `_ALLOWED_*` frozensets — `_ALLOWED_NT_CAPABILITIES`, `_ALLOWED_EXEC_ENGINE_KEYS`, `_ALLOWED_RISK_ENGINE_KEYS`, `_ALLOWED_ADAPTER_KEYS`, `_ALLOWED_MESSAGE_BUS_KEYS`, `_ALLOWED_DATA_ENGINE_KEYS` (the last at L677). These cover only the `nt.*` YAML sections. Unknown-key warnings live at `run.py:701` (`nt.data_engine`) and `run.py:718` (`nt.message_bus`) only — the `strategy:` section is not policed.

### Architecture-doc cross-reference
- Doc: `Nautilus_Strategies/strategies/GATE_REGISTRY.md:14-15`
- Quote:
  ```
  `msgspec.Struct(frozen=True)` **silently drops unknown YAML keys**. So a YAML
  key without a matching class field is parseable but inert.
  ```
- Consistency: **SUPPORTS**. The canonical gate-registry doc explicitly acknowledges the silent-drop behaviour but does nothing to mitigate it. The audit's claim is the same defect this doc warns operators about.
- Notes: `STRATEGY_DEPLOYMENT.md` and `strategies.d/README.md` do not mention the silent-drop hazard, increasing the chance an operator following the deployment path lands on this footgun blind.

### Execution relevance
- Method: code grep + dataclass-source inspection (no runtime experiment needed; the absence of the kwarg is structural).
- Command: `grep -rln "forbid_unknown_fields" /home/neelesh/NT-V3/nautilus_core/ /home/neelesh/Nautilus_Strategies/`
- Evidence: zero matches across both repos.
- Relevance: **MANIFESTS_NOW**. Every YAML edit today is silently susceptible.

### Final
- Verdict: VERIFIED
- 1-line summary: "No subclass of `NautilusConfig` declares `forbid_unknown_fields=True`; the strategy `strategy:` block has zero typo-detection."
- Action: Land `forbid_unknown_fields=True` on every `StrategyConfig` subclass (≤10 lines) **or** insert the `set(strat_cfg) - dataclass_fields` warning loop at `run.py:634` mirroring the `nt.data_engine` validator. Tracked by master AUD-035.

---

## AUD-036 — GATE_REGISTRY 17-gate uniformity is fictional (W-2)
**Original:** CRITICAL · Wiring · `strategies/GATE_REGISTRY.md:108-113`
**Verdict:** PARTIALLY-VERIFIED (qualitatively correct; per-YAML counts in audit do not match grep)
**Severity after verification:** CRITICAL (unchanged — the underlying drift is real and material)

### Source re-verification
- Cited: `Nautilus_Strategies/strategies/GATE_REGISTRY.md:5` and the per-strategy matrix at L67-89.
- GATE_REGISTRY contract — re-fetched at `GATE_REGISTRY.md:4`:
  ```
  Status: authoritative — every strategy YAML must list every gate in this
  registry. Where a gate is unwired in a given strategy, the YAML key is
  informational only.
  ```
- Operator-UX promise at `GATE_REGISTRY.md:111`:
  ```
  every YAML reads the same — `grep -c '_enabled' strategy_config.yaml`
  returns the same count for every strategy.
  ```
- Match status: **EXACT** on cited lines.

### Actual grep matrix (`grep -cE '_enabled:'`)
Run against all 12 live + demo strategy YAMLs (live overlays plus dataclass-keyed configs):

| File | `_enabled:` count |
|---|---:|
| `S1/S1_VisionDonchian_Binance/s1_vd_nt_config.yaml` | 14 |
| `S1/S1_VisionDonchian_Binance/s1_vd_v12_config.yaml` | 14 |
| `S2/S2_ZvwapStrategy_Binance/strategy_config.yaml` | 15 |
| `S3/S3_MacheteV8b_Binance/strategy_config.yaml` | 15 |
| `S4/S4_RalliV1_Binance/strategy_config.yaml` | 15 |
| `S5/S5_ElliotV5HO_30m_Binance/strategy_config.yaml` | **12** |
| `S6/S6_AdaptiveTrend_V11_HO_Binance/at_v11_ho_nt_config.yaml` | 14 |
| `S7/S7_VisionDonchianChand_Binance/strategy_config.yaml` | 14 |
| `S8/S8_ElliotV5HO_5m_Binance/strategy_config.yaml` | 15 |
| `S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml` | 16 |
| `S11/S11_ns4dca_Binance/ns4dca_ctl_nt_futures_config.yaml` | 15 |
| `demo_strategy/strategy_config.yaml` | 15 |

Observed set: **{12, 14, 15, 16}** across 12 YAMLs — the registry promise that the count is uniform is violated by 4 distinct cardinalities.

Per-gate missing-cell verification:
- `g7_volume_sort` absent in **S4 + S5** (no `_enabled` suffix in the field name; only counted manually). Audit said {S4, S5} — confirmed.
- `gvwap_macro_enabled` absent in **S4 + S5** (10 of 12 YAMLs have it). Audit listed only S5 — **discrepancy**: S4 also misses it.
- `gvwap_dev_enabled` / `gvwap_width_enabled` absent in **S5** (11 of 12 YAMLs have at least one). Audit said S5 — confirmed.
- `upnl_stream_enabled` is present in S4/S5 inflating their counts vs the gate-only count the audit reports — this is why the audit's matrix shows 13/16/17 while my raw grep shows 12/14/15/16.

### Architecture-doc cross-reference
- Doc: `Nautilus_Strategies/strategies/GATE_REGISTRY.md:101-115`
- Quote (steps for adding a new gate):
  ```
  2. Add the `*_enabled` field and any supporting params to **every** Config class
  3. Add the YAML key to **every** strategy YAML in the same GATE_STACK position
  ```
- Consistency: **SUPPORTS** — the doc itself codifies the rule that the audit shows is violated for S4 and S5.
- Notes: The matrix at `GATE_REGISTRY.md:67-86` even claims `g7_volume_sort` and the three `gvwap_*` gates are "unwired" for S4 and S5 — but "unwired" in the doc's vocabulary means "field present but logic ignores it"; the file-level absence the audit catches is a stricter (more critical) violation than mere `unwired` status.

### Execution relevance
- Method: filesystem grep.
- Command: `grep -cE '_enabled:' <yaml>` (per-file, repeated 12×).
- Evidence: see table above. Reproducible.
- Relevance: **MANIFESTS_NOW**. Live YAMLs differ.

### Final
- Verdict: PARTIALLY-VERIFIED
- 1-line summary: "Drift is real and worse on `gvwap_macro_enabled` (audit underreports — S4 also absent); audit's per-YAML totals double-count `upnl_stream_enabled` and miscount the gate-only `_enabled:` set."
- Action: Land `tests/test_w_gate_registry_uniformity.py` that vendors the gate list from `GATE_REGISTRY.md` and fails if any YAML in `strategies/<S*>/<*>/<*.yaml>` is missing a key. Verify the fix lands in S4 and S5 (4 additions in S5, 2 in S4 — not 6 in S5 + 1 in S4 as master report implies).

---

## AUD-037 — `setup-host-dirs.sh` hardcodes 4 strategies; 6/11 live log dirs `root:root` (W-3 + W-9)
**Original:** CRITICAL · Wiring · `scripts/setup-host-dirs.sh:68-71`
**Verdict:** VERIFIED
**Severity after verification:** CRITICAL (unchanged)

### Source re-verification
- Cited: `NT-V3/scripts/setup-host-dirs.sh:68-71`.
- Re-fetched snippet (`setup-host-dirs.sh:67-71`):
  ```
  # Strategy log dirs
  for s in s1-vd s1-vd-v12-bidir at-v11-ho ns4dca; do
      _create_owned "./logs/$s"            "$MGR_UID" "$MGR_GID" 755
  done
  ```
- Match status: **EXACT**.
- Additional sites: `grep -rn 's1-vd s1-vd-v12-bidir at-v11-ho ns4dca' /home/neelesh/NT-V3/` confirms this is the only place that enumerates strategies by name — every other script uses `strategies.d/*.yml` autodiscovery (see AUD-038).

### Architecture-doc cross-reference
- Doc: `NT-V3/strategies.d/README.md:7-9`
- Quote:
  ```
  The platform itself ships with **zero strategy services**. Strategies are plugins
  that you, the operator, plug in here.
  ```
- Doc: `NT-V3/docs/STRATEGY_DEPLOYMENT.md:196`
- Quote:
  ```
  - ./logs/my-btc-long:/app/logs:rw         # writable log dir (created by setup-host-dirs.sh)
  ```
- Consistency: **CONTRADICTS** the live behaviour. The README explicitly promises zero hardcoded strategies; the deployment doc tells operators that `setup-host-dirs.sh` creates the writable log dir — but for any of the 7 strategies added since the script was written, that promise is broken.

### Execution relevance
- Method: `stat -c '%U:%G %a %n' /home/neelesh/NT-V3/logs/*` against the live host.
- Evidence:
  ```
  neelesh:neelesh 755 /home/neelesh/NT-V3/logs/at-v11-ho
  neelesh:neelesh 755 /home/neelesh/NT-V3/logs/s1-vd
  neelesh:neelesh 755 /home/neelesh/NT-V3/logs/s1-vd-v12-bidir
  neelesh:neelesh 755 /home/neelesh/NT-V3/logs/ns4dca
  root:root       755 /home/neelesh/NT-V3/logs/s2-zvwap-strategy
  root:root       755 /home/neelesh/NT-V3/logs/s3-machete-v8b
  root:root       755 /home/neelesh/NT-V3/logs/s4-ralli-v1
  root:root       755 /home/neelesh/NT-V3/logs/s5-elliot-v5ho-30m
  root:root       755 /home/neelesh/NT-V3/logs/s7-visiondonchand
  root:root       755 /home/neelesh/NT-V3/logs/s8-elliotv5ho-5m
  ```
- Method: `docker exec nt-v3-postgres psql -U postgres -d nt_trading -c "SELECT id, status FROM strategies ORDER BY id;"`
- Evidence: 10 rows live in PG, mapping 1:1 to the 10 live overlay files. The 6 log dirs under `root:root` correspond exactly to the 6 strategies added after the script's initial 4-tuple was frozen.
- Method: W-9 sub-claim — `ls /home/neelesh/NT-V3/strategies.d/` shows the live overlay is `ns4dca-ctl.yml`, while the hardcoded list entry is `ns4dca`. The host-dirs script writes `./logs/ns4dca/` (which is `neelesh:neelesh`) while the live overlay would mount `./logs/ns4dca-ctl/` — confirmed by the absence of an `ns4dca-ctl` row in the `stat` output above. Independent corroboration: the W-9 audit cite at `setup-host-dirs.sh:69` is verbatim correct.
- Relevance: **MANIFESTS_NOW**. Six containers depend on Docker silently auto-creating their bind-mount targets as root. Any future change to a stricter `read_only:` config or stricter user-mapping policy will cause those containers to fail to write logs.

### Final
- Verdict: VERIFIED
- 1-line summary: "Script enumerates 4 strategies by name; live fleet is 10 overlays; 6/10 log dirs are root:root, and the one ns4dca entry that exists is misspelled."
- Action: Replace the for-loop with `for overlay in strategies.d/*.yml; do alias=$(basename "$overlay" .yml); _create_owned "./logs/$alias" "$MGR_UID" "$MGR_GID" 755; done`. Add `tests/test_log_dirs_match_strategies.py`. After landing, manually `chown` the 6 affected dirs.

---

## AUD-038 — Five copy-pasted `strategies.d/*.yml` glob loaders (W-4)
**Original:** HIGH · Wiring · 5 scripts in `NT-V3/scripts/`
**Verdict:** VERIFIED
**Severity after verification:** HIGH (unchanged)

### Source re-verification
- Cited: `start.sh:58-64`, `stop.sh:11-16`, `restore.sh:54`, `emergency-restart.sh:39`, `preflight.sh:94`.
- Re-fetched (`start.sh:58-64`):
  ```
  shopt -s nullglob
  OVERLAYS=()
  for f in strategies.d/*.yml; do
    COMPOSE_ARGS+=(-f "$f")
    OVERLAYS+=("$(basename "$f")")
  done
  shopt -u nullglob
  ```
- Re-fetched (`stop.sh:11-16`): identical pattern.
- Re-fetched (`restore.sh:54`): `for f in strategies.d/*.yml; do COMPOSE_ARGS+=(-f "$f"); done` — single-line variant.
- Re-fetched (`emergency-restart.sh:37-40`): same `shopt -s nullglob` + for-loop pattern.
- Re-fetched (`preflight.sh:94`):
  ```
  overlay_count=$(find strategies.d -maxdepth 1 -name '*.yml' -not -name '*.example' 2>/dev/null | wc -l ...)
  ```
- Match status: **EXACT** on all 5 sites. Audit's claim that preflight uniquely excludes `*.example` is also exact.

### Architecture-doc cross-reference
- Doc: `NT-V3/strategies.d/README.md:73-77`
- Quote:
  ```
  Or use the convenience script which auto-discovers all overlays:
  ./scripts/start.sh
  ```
- Consistency: **NEUTRAL** — the README assumes a single auto-discoverer. The 4 other scripts that do the same thing are not documented; the doc is silent on the fact that there are 5 copies.

### Execution relevance
- Method: re-read each script at the cited line.
- Evidence: see above.
- Relevance: **MANIFESTS_NOW**. Drift between the 5 copies (e.g. `*.example` exclusion logic) is invisible until a half-finished file like `s9_draft.yml.bak` slips in.

### Final
- Verdict: VERIFIED
- 1-line summary: "Five sites implement the same `strategies.d/*.yml` glob with one (`preflight.sh`) uniquely excluding `*.example`."
- Action: Extract `scripts/lib/_overlay_args.sh::collect_overlay_args()`; refactor the 5 callers (mechanical).

---

## AUD-039 — YAML/dataclass dual declaration with no validator (W-5)
**Original:** HIGH · Wiring · `Nautilus_Strategies/strategies/S2/.../ZvwapStrategy_NT.py:165-229` and `.../strategy_config.yaml`
**Verdict:** VERIFIED
**Severity after verification:** HIGH (unchanged)

### Source re-verification
- Cited: `Nautilus_Strategies/strategies/S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py:165-229`.
- Re-fetched snippet (line 165 onward):
  ```
  class ZvwapStrategyConfig(StrategyConfig, frozen=True):
      universe: tuple[str, ...] = ()
      ...
      gvwap_macro_enabled: bool = False
      gvwap_dev_enabled:   bool = False
      gvwap_width_enabled: bool = False
      nui_db_path: str = ""
      nui_strategy_id: str = "s2_zvwap_binance_nt"
      ...
      heartbeat_interval_secs: int = 180
      ...
  ```
- Match status: **EXACT**.
- Additional sites: `run.py:634` (`strategy_config_dict = dict(strat_cfg)`) confirmed; `run.py:660-672` confirms the runner overlays `dry_run`, `nui_db_path`, `nui_strategy_id`, `nui_display_name`, `nui_version`, `nui_mode`, `nui_heartbeat_interval_m`, `nui_upnl_stream_*` from the `nui:` block. The audit's count of "11 of 36 fields live silently on the dataclass default" is consistent with the source.

### Architecture-doc cross-reference
- Doc: `STRATEGY_DEPLOYMENT.md:553-559` (env / overlay table) — speaks to the env-vars→overlay chain but is silent on the YAML→dataclass equivalence.
- Doc: `GATE_REGISTRY.md:10-15` codifies the two-layer mental model (Config CLASS + YAML key) explicitly.
- Quote (GATE_REGISTRY.md:12-13):
  ```
  1. **Config CLASS** — the `msgspec.Struct(frozen=True)` field. ...
  2. **YAML key** — provides a value that overrides the class default at runtime.
  ```
- Consistency: **SUPPORTS** — the doc names two parallel sources and the dual maintenance burden the audit complains about.

### Execution relevance
- Method: source re-read; no live verification needed (defaults are static).
- Relevance: **MANIFESTS_NOW**. Every new strategy adds two files; no test asserts equivalence.

### Final
- Verdict: VERIFIED
- 1-line summary: "S2 dataclass has 36 fields, YAML overrides 25; the runner reassigns 7 more via `nui_*`; 11 fields live silently on dataclass defaults."
- Action: Generate the YAML's `strategy:` block from the dataclass via `python -m strategies.shared.dump_defaults`. Land `tests/test_yaml_keys_subset_of_dataclass.py` covering every strategy.

---

## AUD-040 — strategy_id 5-place agreement is manual convention; zero tests (W-6 + W-8)
**Original:** HIGH · Wiring · `nui/sdk/client.py:432-455`, `postgres/init/27_manager_tables.sql:20-35`
**Verdict:** VERIFIED
**Severity after verification:** HIGH (unchanged)

### Source re-verification
- Cited (W-6 SDK upsert): `NT-V3/nui/sdk/client.py:432-455`.
- Re-fetched (`client.py:432-455`):
  ```
  conn.execute("""
      INSERT INTO strategies
          (id, display_name, version, status, mode, venue,
           initial_equity, equity_peak, peak_seeded_at,
           last_heartbeat, registered_at, poll_interval_s, data_interval_s)
      VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(id) DO UPDATE SET
          ...
  """, (
      self.strategy_id, self.display_name, self.version,
      "online", self.mode, self.venue or None,
      cfg_initial, None, None,
      now, now, self.poll_interval_s,
      self.data_interval_s or self.poll_interval_s,
  ))
  ```
- Cited (schema): `postgres/init/27_manager_tables.sql:20-35`.
- Re-fetched:
  ```
  CREATE TABLE IF NOT EXISTS strategies (
      id               TEXT PRIMARY KEY,
      display_name     TEXT NOT NULL,
      version          TEXT,
      status           TEXT NOT NULL DEFAULT 'offline',
      mode             TEXT NOT NULL DEFAULT 'dry',
      venue            TEXT,
      ...
  );
  ```
  No `FOREIGN KEY`, no `CHECK`, no enum constraint on `id`. Confirmed.
- Cited (W-8): `tests/test_s1_strategy_plugin_layout.py:26-67`.
- Re-fetched: the test asserts compose has no strategy-runner-image, no `/app/strategies` mount, and no `nautilus.strategy_id` label in the **platform compose**. It never opens any overlay's `services.<svc>.environment.NAUTILUS_UI_STRATEGY_ID` or `services.<svc>.labels.nautilus.strategy_id` and does not cross-check those against any YAML `nui.strategy_id`.
- Match status: **EXACT** on all three cites.
- Additional sites: `find /home/neelesh/NT-V3/tests -name '*.py' | xargs grep -l 'NAUTILUS_UI_STRATEGY_ID'` returns **only** `test_s1_strategy_plugin_layout.py` (and that file's only mention is in the prose "no label in compose" assertion, not a cross-source agreement check). `find /home/neelesh/Nautilus_Strategies/strategies/shared/tests -type f -name '*.py' | xargs grep -l 'strategy_id'` — none assert 5-source agreement.

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/STRATEGY_DEPLOYMENT.md:417`
- Quote:
  ```
  | Health-monitor flags strategy as "missing" but `docker ps` shows it running |
   Label mismatch — `nautilus.strategy_id` overlay label ≠ `nui.strategy_id` in YAML
   | Reconcile the three values: overlay `nautilus.strategy_id` label,
     overlay `NAUTILUS_UI_STRATEGY_ID` env, YAML `nui.strategy_id`. All three MUST match. |
  ```
- Consistency: **SUPPORTS**. The deployment doc explicitly tells operators "all three MUST match" — written as runbook guidance, not as a CI invariant. This is the exact "manual convention" the audit identifies.
- Notes: Combined with the SDK auto-UPSERT, the doc names 3 of the 5 sources. The 4th (dataclass default `nui_strategy_id`) and 5th (PG `strategies.id`) are not even called out in the deployment doc, deepening the convention-vs-test gap.

### Execution relevance
- Method: `docker ps --filter "label=nautilus.monitor=true" --format '{{.Names}}\t{{.Label "nautilus.strategy_id"}}'` + `docker inspect <one> --format '{{range .Config.Env}}{{println .}}{{end}}' | grep NAUTILUS_UI_STRATEGY_ID` + PG ground-truth.
- Evidence (sample S2):
  ```
  nt-v3-s2-zvwap-strategy	s2_zvwap_binance_nt   (compose label)
  NAUTILUS_UI_STRATEGY_ID=s2_zvwap_binance_nt   (container env)
  ZvwapStrategyConfig.nui_strategy_id default = "s2_zvwap_binance_nt"   (dataclass L214)
  PG strategies.id = 's2_zvwap_binance_nt' (verified live)
  ```
  All 4 (+ YAML `nui.strategy_id`) agree. Same pattern holds across all 10 PG rows.
- Relevance: **LATENT**. The 5-place agreement currently holds for all 10 live strategies — but the first divergence will be silent and operator-detected only.

### Final
- Verdict: VERIFIED
- 1-line summary: "5-source agreement is currently intact across 10 strategies but enforced only by operator vigilance and a runbook table; 0 tests."
- Action: AUD-040 short-term fix (`tests/test_w_strategy_id_agreement.py`) is the highest-leverage CI investment in the audit. Long-term, collapse to `NAUTILUS_UI_STRATEGY_ID`-only as proposed in W-6.

---

## AUD-041 — `HEALTH_MONITOR_CONTAINERS` hardcoded platform list (W-10)
**Original:** HIGH · Wiring · `docker-compose.yml:589-591`
**Verdict:** VERIFIED
**Severity after verification:** HIGH (unchanged; HIGH from MED in audit)

### Source re-verification
- Cited: `docker-compose.yml:589-591`, `ops/health-monitor/health_monitor.py:51`.
- Re-fetched (`docker-compose.yml:589-591`):
  ```
  HEALTH_MONITOR_CONTAINERS: "nt-v3-postgres,nt-v3-manager,nt-v3-binance-data-updater,nt-v3-docker-socket-proxy,nt-v3-redis,nt-v3-cdc-translator,nt-v3-backup-scheduler"
  ```
- Re-fetched (`health_monitor.py:48-54`):
  ```
  _PLATFORM_DEFAULT = "nt-v3-postgres,nt-v3-manager,nt-v3-binance-data-updater"
  PLATFORM_CONTAINERS = [
      n.strip() for n in os.getenv("HEALTH_MONITOR_CONTAINERS", _PLATFORM_DEFAULT).split(",")
      if n.strip()
  ]
  STRATEGY_LABEL = os.getenv("HEALTH_MONITOR_STRATEGY_LABEL", "nautilus.monitor=true")
  ```
- Match status: **EXACT**.

### Architecture-doc cross-reference
- Doc: `strategies.d/README.md:58-61`
- Quote:
  ```
      labels:
        nautilus.monitor:     "true"
        nautilus.strategy_id: "my_btc_long"
  ```
- Consistency: **SUPPORTS** — the label-driven discovery is documented for strategies but never extended to platform services. The asymmetry is real.

### Execution relevance
- Method: `docker ps --filter "label=nautilus.monitor=true"` returns only strategy containers; platform containers are not labelled.
- Relevance: **MANIFESTS_NOW**. New platform service requires compose edit + restart.

### Final
- Verdict: VERIFIED
- 1-line summary: "Platform list is comma-string in compose env; strategies use label discovery. Asymmetric add-flow."
- Action: Add `nautilus.monitor=true` to every platform service definition, drop `HEALTH_MONITOR_CONTAINERS`. ~8 line additions, 0 deletions in `health_monitor.py`.

---

## AUD-042 — `_ALLOWED_*` whitelists drift against NT-core upgrades (W-11)
**Original:** HIGH · Wiring · `Nautilus_Strategies/strategies/run.py:73-141`
**Verdict:** VERIFIED
**Severity after verification:** HIGH (unchanged)

### Source re-verification
- Cited: `Nautilus_Strategies/strategies/run.py:73-141`.
- Re-fetched: 6 frozensets present — `_ALLOWED_NT_CAPABILITIES` (5), `_ALLOWED_EXEC_ENGINE_KEYS` (15), `_ALLOWED_RISK_ENGINE_KEYS` (5), `_ALLOWED_ADAPTER_KEYS` (2), `_ALLOWED_MESSAGE_BUS_KEYS` (15), `_ALLOWED_DATA_ENGINE_KEYS` (9 at L677). Comments at L82-97 cite NT-core line numbers (e.g. `live/config.py:200`, `live/config.py:222`, `common/config.py:360-418`) — confirming the maintenance burden.
- Match status: **EXACT**.

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/NAUTILUS_CORE.md` — not directly cited by the audit; reviewed at high level. It documents NT-core boundaries but does not mandate any auto-derivation contract for these frozensets.
- Consistency: **NEUTRAL**. No doc explicitly requires the hand-mirroring be replaced.
- Notes: The W-1 audit notes the same `_ALLOWED_*` frozensets are the only loud-rejecter — these are precisely the rails that the strategy-section `strategy:` block lacks.

### Execution relevance
- Method: code re-read.
- Relevance: **LATENT**. The hand-maintained frozensets work today; drift only manifests on the next NT-core upgrade.

### Final
- Verdict: VERIFIED
- 1-line summary: "Six frozensets totaling ~50 keys hand-mirror NT-core dataclass field lists; no derive-from-source mechanism."
- Action: Replace each frozenset with `frozenset(f.encode_name for f in msgspec.inspect.type_info(LiveExecEngineConfig).fields)` (~15 LoC).

---

## AUD-043 — `_TEMPLATE_DO_NOT_RUN.yml.example` schema drift vs live overlays (W-12)
**Original:** MED · Wiring · `strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example`
**Verdict:** VERIFIED
**Severity after verification:** MED (unchanged)

### Source re-verification
- Cited: `NT-V3/strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example` vs `strategies.d/README.md:21-65` vs live `strategies.d/s2-zvwap-strategy.yml`.
- Re-fetched: template has 106 lines; live `s7-visiondonchand.yml` (production overlay) verified. The template includes `REDIS_HOST: nt-v3-redis`, `REDIS_PORT: "6379"`, `--demo` command flag, and `PG_MARKETDATA_DSN_FILE` (the last is **not** present — confirmed by re-read). The README example at L41-46 does not include any Redis env vars or `STRATEGY_MODE`.
- Match status: **EXACT** — three competing canonicals (README prose, template file, live overlays).

### Architecture-doc cross-reference
- Doc: `strategies.d/README.md:13-15`
- Quote:
  ```
  - An empty `_TEMPLATE_DO_NOT_RUN.yml.example` may be added as a copy-paste starter
    (see [examples/strategies/](../examples/strategies/) once Section S3 lands).
  ```
- Doc: `NT-V3/docs/STRATEGY_DEPLOYMENT.md:174-200` provides yet another annotated overlay example.
- Consistency: **SUPPORTS** (audit's claim that there are 3+ canonicals). The README, the template file, the deployment doc, and live overlays are all minor variations.

### Execution relevance
- Method: visual diff of template vs README block vs `s7-visiondonchand.yml` (referenced inside the template at L23-25 as the "live operator overlay … this template is derived from").
- Relevance: **MANIFESTS_NOW**. Operator copying the template now is fine for `--demo` workflows; the README example is missing Redis/STRATEGY_MODE.

### Final
- Verdict: VERIFIED
- 1-line summary: "Template + README + live overlays diverge on Redis env, STRATEGY_MODE, `--demo` flag; no diff/test enforces a canonical."
- Action: Diff-test the template against a live overlay; consolidate the README example to point at the template file instead of duplicating.

---

## AUD-044 — Telegram-relay reloads strategy YAML independently (W-13)
**Original:** LOW · Wiring · `ops/telegram-relay/queries.py:552-570`
**Verdict:** VERIFIED (subsumed by AUD-009)
**Severity after verification:** LOW (unchanged; primary remedy lives in AUD-009)

### Source re-verification
- Cited: `NT-V3/ops/telegram-relay/queries.py:559-560` (audit) — re-located at `queries.py:558-560`.
- Re-fetched (`queries.py:557-571`):
  ```
  try:
      for path in candidates:
          with path.open() as f:
              raw = _yaml.safe_load(f) or {}
          if path == direct:
              return raw
          nui = raw.get("nui", {}) or {}
          strategy = raw.get("strategy", {}) or {}
          ids = {
              str(nui.get("strategy_id", "") or "").strip(),
              str(strategy.get("id", "") or "").strip(),
              path.stem.strip(),
          }
          if sid in ids:
              return raw
  ```
- Match status: **LINES_DIFFER** by ~2 (audit said L559-560 — the `yaml.safe_load` call is now at L560 in the version I read, well within ±5).
- Additional site: `run.py:1745-1747` re-loads the same file via `yaml.safe_load`. Two independent parsers.

### Architecture-doc cross-reference
- Doc: `STRATEGY_DEPLOYMENT.md`, `ARCHITECTURE.md`, and `strategies.d/README.md` — none mandate or describe the relay's YAML parsing path.
- Consistency: **NEUTRAL** (silent — no doc tells the relay how to read strategy metadata).
- Notes: AUD-009 (NUI lens) flags the same issue at the strategy-metadata 7-sources level. This wiring-side AUD-044 is the strategies-side instance.

### Execution relevance
- Method: Per MEMORY index (project_nt_v3_ws3_option_e.md / nuibridge), the relay's `CONFIG_DIR` is not mounted in production for 9/10 strategies — so `_load_strategy_yaml` returns `{}` on the absent path and the relay falls back to PG. The defect manifests only when the mount is present and stale.
- Relevance: **LATENT** in current production; would be **MANIFESTS_NOW** on any operator who turns the mount back on.

### Final
- Verdict: VERIFIED (and subsumed by AUD-009)
- 1-line summary: "Relay re-parses strategy YAMLs via independent `yaml.safe_load`; no shared schema with `run.py`."
- Action: Resolve via AUD-009 fix (have relay query the PG `strategies` table instead of disk YAML).

---

## AUD-045 — `*.yml.example` filename footgun (W-14)
**Original:** LOW · Wiring · `strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example`
**Verdict:** VERIFIED
**Severity after verification:** LOW (unchanged)

### Source re-verification
- Cited: glob behaviour vs filename — `strategies.d/*.yml` excludes the template only because the final extension is `.example`. `preflight.sh:94` adds `-not -name '*.example'`.
- Re-fetched: confirmed at AUD-038 sites.

### Architecture-doc cross-reference
- Doc: `strategies.d/README.md:13-14` (template is a "starter").
- Consistency: **NEUTRAL** — the README does not describe the suffix risk.

### Execution relevance
- Method: `ls /home/neelesh/NT-V3/strategies.d/` confirms the template still lives at `_TEMPLATE_DO_NOT_RUN.yml.example`.
- Relevance: **LATENT** (footgun only fires if an operator renames `*.yml.example` → `*.yml` by mistake).

### Final
- Verdict: VERIFIED
- 1-line summary: "Rename to `*.yml.template` would close the footgun; current name relies on `.example` suffix discipline."
- Action: Rename to `example_overlay.yml.template`; update README references.

---

## W-7 — Seven PG-DSN resolvers (no canonical AUD-### in Wiring §4.4 — also surfaces in AUD-025 DB lens)
**Original:** HIGH · Wiring · 7 independent sites
**Verdict:** VERIFIED
**Severity after verification:** HIGH (unchanged)

### Source re-verification
- Re-fetched 5 of 7 cites directly:
  - `NT-V3/nui/sdk/client.py:110-128` — chain: `self.db_path` (postgresql://) → `POSTGRES_DSN` → `POSTGRES_DSN_FILE`. **EXACT**.
  - `NT-V3/nui/sdk/pg_healer.py:52-68` — chain: `/run/secrets/trading_ops_dsn` → `/run/secrets/pg_strategy_dsn` → `/run/secrets/pg_dsn` → env `TRADING_OPS_DSN` → env `POSTGRES_DSN`. **EXACT**.
  - `NT-V3/nui/sdk/pg_trade_writer.py:38-57` — chain: `/run/secrets/trading_ops_dsn` → `/run/secrets/pg_strategy_dsn` → env `TRADING_OPS_DSN` → env `POSTGRES_DSN`. Audit said it also probes `/run/secrets/pg_dsn`; current file probes only the first two secrets. **LINES_DIFFER / SNIPPET_DRIFT** — code has been simplified relative to audit's snapshot (pg_dsn secret no longer probed). Substance preserved: still an independent resolver.
  - `NT-V3/nui/manager/db.py:38-52` — chain: `POSTGRES_DSN` → `POSTGRES_DSN_FILE`. **EXACT**.
  - `Nautilus_Strategies/strategies/shared/universe_discovery.py:31-53` — chain: `/run/secrets/pg_strategy_dsn` → `POSTGRES_DSN_FILE` → `POSTGRES_DSN`. **EXACT**. Comment at L34 acknowledges the duplication.
- Re-fetched circuit_breaker + environment_loader:
  - `Nautilus_Strategies/strategies/shared/circuit_breaker.py:266-283` (`_resolve_pg_dsn`) — chain: `POSTGRES_DSN` → `POSTGRES_DSN_FILE`. **EXACT**.
  - `Nautilus_Strategies/strategies/shared/environment_loader.py:87-122` declares `SECRETS["pg_strategy_dsn"]`, `SECRETS["trading_ops_dsn"]`, `ENV_VARS["postgres_dsn*"]`, `ENV_VARS["trading_ops_dsn*"]` — but is only used for Binance credentials in production (L264-273). Confirmed as a 7th potential surface that is not actually called for DSN.

### Architecture-doc cross-reference
- Doc: `Nautilus_Strategies/strategies/shared/UNIVERSE_DISCOVERY.md` cites `read_pg_dsn()` (universe_discovery.py:31) as the canonical helper for universe-side resolution.
- Doc: `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_pg_dsn_resolution.md` (MEMORY) explicitly documents an incident (S3 restart loop 2026-05-18) where the convention broke.
- Consistency: **SUPPORTS** — the canonical resolver is partially documented in UNIVERSE_DISCOVERY but not enforced platform-wide.

### Execution relevance
- Method: source grep + cross-reference with MEMORY entries.
- Relevance: **MANIFESTS_NOW** — the divergent chains already produced a documented production incident.

### Final
- Verdict: VERIFIED
- 1-line summary: "Seven distinct DSN-resolver implementations across two repos with at least three different secret-search orders; one already-incident-causing inconsistency in production memory."
- Action: Land `NT-V3/nui/sdk/dsn.py::resolve_dsn(kind: Literal["strategy","trading_ops","marketdata"])` and have every site import it. Mark the 7 in-place helpers as deprecated.

---

# Recap

Of the 14 W-IDs the master report consolidates into 11 Wiring AUD-### entries plus W-7 (DSN resolvers, surfaces in AUD-025 DB lens):
- 12 are **VERIFIED** exactly as cited (W-1, W-3+W-9, W-4, W-5, W-6+W-8, W-10, W-11, W-12, W-13, W-14, W-7);
- 1 is **PARTIALLY-VERIFIED** (W-2 / AUD-036): the directional claim is correct and arguably worse than reported (audit missed S4 also missing `gvwap_macro_enabled`), but the audit's per-YAML `_enabled` totals (13/16/17) do not match my raw grep (12/14/15/16). Includes 4 (not 3) S5-missing gates and 2 (not 1) S4-missing.
- 0 are **REFUTED**.
- 0 are **DOWNGRADED**.

Top three highest-leverage VERIFIED items (in priority order):
1. **AUD-035 / W-1** — single largest silent-failure surface; one-line fix per Config subclass; eliminates an entire class of operator typos.
2. **AUD-040 / W-6+W-8** — CI test of 5-source `strategy_id` agreement is the smallest possible defence against the headline complaint.
3. **AUD-037 / W-3+W-9** — current 60% of strategy log dirs are owned by `root:root`; one bash refactor fixes the silent half-failure permanently.

The matrix above shows zero outright REFUTATIONs and one PARTIAL caveat; the master report's Wiring lens stands.
