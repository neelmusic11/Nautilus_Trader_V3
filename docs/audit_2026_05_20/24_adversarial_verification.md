# A6 — Adversarial Verification Annex (2026-05-20)

**Scope:** Adversarial verification of every A6 finding in `14_adversarial_findings.md` (13 findings, A-01..A-13), mapped to canonical `AUD-###` IDs in `AUDIT_NT-V3_2026_05_20.md`.

**Method:** Read-only. For each finding:
1. Re-fetch cited code with ±5 lines context (match status: EXACT / LINES_DIFFER / SNIPPET_DRIFT).
2. Cross-reference at least one architecture / sys_docs / strategies-repo doc (consistency: SUPPORTS / NEUTRAL / CONTRADICTS).
3. Reproduce the failure read-only (state inspection only; never trigger writes). Decide: MANIFESTS_NOW / LATENT / DEAD-CODE / NOT-LOAD-BEARING.
4. 4-state verdict: VERIFIED / PARTIALLY-VERIFIED / DOWNGRADED / REFUTED.

**Verdict matrix (filled at end):** _see Matrix section below._

---

## AUD-020 (A-01) — `live_trades` ON CONFLICT references non-existent unique index
**Original:** CRITICAL · Adversarial · DB / `live_trades` insert path
**Trigger:** Any non-`ns4dca` strategy's first `PgTradeWriter.log_trade_open` after the 2026-05-19 deploy.
**Blast radius:** All 10 non-`ns4dca` strategies — silent `pg_id=None`, phantom open at venue with no PG row, doubled-row race on next bridge cycle.
**Verdict:** **REFUTED**
**Severity after verification:** ~~CRITICAL~~ → INFORMATIONAL (the partial index IS present today)

### Source re-verification
- Cited: `postgres/init/36_live_trades_unique_open.sql:87-89` and `nui/sdk/pg_trade_writer.py:243-245`
- Re-fetched migration snippet (lines 87-89):
  ```
  CREATE UNIQUE INDEX IF NOT EXISTS uniq_live_trades_open
      ON live_trades (strategy_id, symbol, pos_dir)
      WHERE status = 'open';
  ```
- Re-fetched writer (lines 243-245):
  ```
  ON CONFLICT (strategy_id, symbol, pos_dir)
      WHERE status = 'open'
  DO NOTHING
  ```
- Match status: **EXACT** for both citations. Note: the bare-except claimed at `pg_trade_writer.py:294-307` has shifted to `:287-292` (SNIPPET_DRIFT, cosmetic).

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/ARCHITECTURE.md:548-560`
- Quote: "The strategy process is the only writer for the WS-2 schema (via the in-process bridge actor). … NT Cache … is the truth source … PostgreSQL is downstream projection."
- Consistency: **SUPPORTS** the partial-index guard intent — the partial index is the SQL-side belt-and-braces against the 4-writer fan-in named in AUD-019.
- Notes: ARCHITECTURE does not describe migration ledger / DDL-applied gating, so doc is silent on the "may have failed to apply" failure mode the finding posits.

### Execution relevance — reproduction attempt
- Method: live `psql` from inside the `nt-v3-postgres` container; enumerate live indexes on `live_trades` to test the finding's claim.
- Command: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT indexname FROM pg_indexes WHERE tablename='live_trades' ORDER BY indexname;"`
- Evidence (verbatim output):
  ```
              indexname
   ---------------------------------
    idx_live_trades_entry_ts_ns
    idx_live_trades_nt_position_id
    idx_live_trades_opening_order
    idx_live_trades_recon_status
    idx_live_trades_strategy_status
    idx_live_trades_symbol
    idx_lt_direction
    idx_lt_entry_tag
    idx_lt_exit_ts
    idx_lt_venue_order_id
    live_trades_pkey
    uniq_live_trades_open
   (12 rows)
  ```
- Verified definition:
  ```
   CREATE UNIQUE INDEX uniq_live_trades_open ON public.live_trades USING btree (strategy_id, symbol, pos_dir) WHERE (status = 'open'::text)
  ```
- Reproduced? **NO** — `uniq_live_trades_open` is PRESENT in production. The finding's central claim ("# uniq_live_trades_open is MISSING") is no longer accurate at audit-verification time.
- Detectability today: P0 TODO at `AUDIT_NT-V3_2026_05_20_TODO.md:16-17` proposes `tests/test_pg_indexes_present.py` boot gate; not yet wired but no longer load-bearing.

### Final
- Verdict: **REFUTED**
- 1-line summary: "Index `uniq_live_trades_open` IS present in live PG; the precondition for `InvalidColumnReference` no longer holds — verification supersedes the audit-time snapshot."
- Action: Strike AUD-020 from the firing-now register; keep the boot-time `test_pg_indexes_present.py` gate proposal as defence-in-depth so future PG resets cannot silently regress. Re-verify migration applied date if needed via `pg_class.relfilenode` mtime.

---

## AUD-001 (A-02) — `manager.py` symbol_normalization triple-fallback degrades silently
**Original:** CRITICAL · Adversarial · Wiring / NUI manager
**Trigger:** Operator-retry of a failed entry whose Binance instrument carries a `1000WHY` / `1000X` prefix.
**Blast radius:** Wrong logical symbol passed to operator-retry mechanism → command targets wrong symbol or no-ops; user-visible "retry failed silently".
**Verdict:** **PARTIALLY-VERIFIED** (the import-fallback chain IS live and silent; but the worst-case 1000WHY/1000X miscall is not actually reachable through the cited code path)
**Severity after verification:** CRITICAL → **HIGH** (footgun structurally present; near-term observable harm narrower than claimed)

### Source re-verification
- Cited: `nui/manager/manager.py:91-100` (try-except chain) and `:64-80` (futures_map)
- Re-fetched (manager.py:60-100 in current tree):
  ```
  60  def _fallback_normalize_logical_symbol(value: str) -> str:
  ...
  68      futures_map = {
  69          "1000PEPE": "PEPE",
  ...
  80          "1000000MOG": "MOG",
  81      }
  82      raw = futures_map.get(raw, raw)
  83      if raw.startswith("1000000"): return raw[7:]
  84      if raw.startswith("1000"):    return raw[4:]
  85      if raw.startswith("1M"):      return raw[2:]
  86      return raw
  91  def _normalize_operator_retry_symbol(value: str) -> str:
  92      try:
  93          from strategies.shared.symbol_normalization import normalize_logical_symbol
  94      except ImportError:
  95          try:
  96              from strategy_actor.shared.symbol_normalization import normalize_logical_symbol
  97          except ImportError:
  98              normalize_logical_symbol = _fallback_normalize_logical_symbol
  99      return normalize_logical_symbol(value)
  ```
- Match status: **EXACT** for the try-except chain. The `futures_map` block claimed at "manager.py:64-80" actually lives at `:68-81` (SNIPPET_DRIFT, +4 lines). The fallback `_FUTURES_PREFIX_MAP` is missing `1000WHY` / `1000X` — verified.
- Canonical `strategies/shared/symbol_normalization.py` ALSO has only the 11-entry `_FUTURES_PREFIX_MAP` (no `1000WHY`/`1000X`). The 2026-05-17 addition was to a DIFFERENT, inverse-direction map `_FUTURES_SYMBOL_MAP` at canonical `:21-26` ("WHY":"1000WHY", "X":"1000X"). This map is used by `to_futures_ticker`, not `normalize_logical_symbol`.

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/ARCHITECTURE.md:141-145`
- Quote:
  ```
  ├── strategy_actor/
  │   └── shared/               ← 25 shared Python modules
  │       ├── nui_bridge_actor.py  ← THE integration point
  ```
- Consistency: **CONTRADICTS** the finding's "orphan/stale dead weight" framing — ARCHITECTURE.md still presents `strategy_actor/shared/` as the live integration point. The doc is out of date (the live actor is now in the strategies repo per AUD-004), but the orphan tree is not labelled as deprecated anywhere in the architecture doc.

### Execution relevance — reproduction attempt
- Method: `docker exec` both fallback tiers from inside the running manager container.
- Command 1: `docker exec nt-v3-manager python -c "from strategies.shared.symbol_normalization import normalize_logical_symbol; print('OK')"`
- Evidence (verbatim):
  ```
  Traceback (most recent call last):
    File "<string>", line 1, in <module>
  ModuleNotFoundError: No module named 'strategies'
  ```
- Command 2: `docker exec nt-v3-manager python -c "from strategy_actor.shared.symbol_normalization import normalize_logical_symbol; print('OK')"`
- Evidence (verbatim):
  ```
  Traceback (most recent call last):
    File "<string>", line 1, in <module>
  ModuleNotFoundError: No module named 'strategy_actor'
  ```
- Trace by hand of fallback for the claimed pathological inputs:
  - `1000WHYUSDT` → strip USDT → `1000WHY` → `futures_map.get(...,raw)` → `1000WHY` (miss) → starts-with `1000` → `WHY` ✓
  - `1000XUSDT`   → strip USDT → `1000X`   → `1000X` (miss) → starts-with `1000` → `X` ✓
  - These match the canonical implementation byte-for-byte for these inputs (canonical also routes through `_FUTURES_PREFIX_MAP` miss → `normalize_binance_base` 1000-strip).
- Reproduced? **LATENT** — the silent triple-fallback chain IS confirmed in production. Both Tier 1 and Tier 2 imports fail; the local fallback always runs. **However**, the specific 1000WHY / 1000X mis-normalization claim is NOT load-bearing: the `1000`-prefix strip on line 84 produces the correct logical symbol for any unmapped `1000FOO` input. The footgun is structural (silent fallback masks divergence), not the cited inputs.
- Detectability today: None — both except branches eat the ImportError with no log line. The orphan's `normalize_logical_symbol` (lines 32-42, frozen at `b2105e9`) is byte-identical to canonical for this single function, so Tier 2 also gives correct output even when it does resolve.

### Final
- Verdict: **PARTIALLY-VERIFIED**
- 1-line summary: "Silent triple-fallback IS load-bearing in production (Tiers 1 & 2 both fail today), but the cited 1000WHY/1000X mis-normalization is not reachable via the fallback's prefix-strip clause — the deeper risk is the precedent (any future canonical-only map entry diverges silently)."
- Action: Keep the AUD-001 fix (bake the canonical module into the manager image + delete the orphan tree). Re-prioritise blast-radius rationale to "any future canonical-only logic added to `normalize_logical_symbol` diverges silently across 13 dual-tier import sites in `manager.py`" — not the specific 1000WHY example. Update ARCHITECTURE.md:141-145 to remove the orphan from the tree diagram.

---

## AUD-037 (A-03) — `setup-host-dirs.sh` 4-strategy hardcode; 6/11 log dirs `root:root`
**Original:** CRITICAL · Adversarial · Wiring / setup script
**Trigger:** Add a strategy YAML and run `./scripts/start.sh` — Docker auto-creates the bind-mount target as `root:root`.
**Blast radius:** Strategy containers running with `read_only: true` cannot write to their log volume; logs silently missing; "healthy" heartbeat misleads operator.
**Verdict:** **VERIFIED**
**Severity after verification:** CRITICAL (unchanged)

### Source re-verification
- Cited: `scripts/setup-host-dirs.sh:68-71`
- Re-fetched snippet:
  ```
  68  # Strategy log dirs
  69  for s in s1-vd s1-vd-v12-bidir at-v11-ho ns4dca; do
  70      _create_owned "./logs/$s"            "$MGR_UID" "$MGR_GID" 755
  71  done
  ```
- Match status: **EXACT**

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/OPERATIONS.md:48`
- Quote: "Review logs | `make logs-manager | tail -500` | Look for WARN / ERROR"
- Consistency: **NEUTRAL** — operations doc assumes logs are accessible but does not enforce or test ownership. No mention of host-side log-dir provisioning. The asymmetric outcome (logs present for some strategies, missing for others) is not documented anywhere as a known mode.

### Execution relevance — reproduction attempt
- Method: `stat`/`ls` on the live `./logs` tree from the host; confirm both ownership and that root-owned dirs contain no log artefacts (i.e. the strategy has nothing to write or cannot write).
- Command: `ls -la /home/neelesh/NT-V3/logs/`
- Evidence (verbatim):
  ```
  drwxr-xr-x  2 neelesh neelesh 4096 Apr 25 07:11 at-v11
  drwxr-xr-x  2 neelesh neelesh 4096 Apr 27 09:59 at-v11-ho
  drwxr-xr-x  2 neelesh neelesh 4096 Apr 25 07:11 ns4dca
  drwxr-xr-x  2 neelesh neelesh 4096 Apr 25 07:11 s1-vd
  drwxr-xr-x  2 neelesh neelesh 4096 Apr 27 09:59 s1-vd-v12-bidir
  drwxr-xr-x  2 root    root    4096 May 17 18:38 s2-zvwap-strategy
  drwxr-xr-x  2 root    root    4096 May 17 18:38 s3-machete-v8b
  drwxr-xr-x  2 root    root    4096 May 20 23:51 s4-ralli-v1
  drwxr-xr-x  2 root    root    4096 May 20 23:51 s5-elliot-v5ho-30m
  drwxr-xr-x  2 root    root    4096 May 17 18:38 s7-visiondonchand
  drwxr-xr-x  2 root    root    4096 May 17 18:38 s8-elliotv5ho-5m
  ```
- Followup `ls /home/neelesh/NT-V3/logs/s2-zvwap-strategy/`:
  ```
  total 8
  drwxr-xr-x  2 root    root    4096 May 17 18:38 .
  drwxrwxr-x 17 neelesh neelesh 4096 May 20 23:51 ..
  ```
  (empty — no log files ever materialised; matches the blast radius)
- Live mount confirmed via `docker inspect nt-v3-s2-zvwap-strategy`:
  `/home/neelesh/NT-V3/logs/s2-zvwap-strategy -> /app/logs (rw rw=true)`.
- Reproduced? **MANIFESTS_NOW** — 6 of 11 strategy log dirs (s2, s3, s4, s5, s7, s8) are `root:root`. The s2 dir is empty after 4 days of runtime → strategy container cannot persist any log line to disk.
- Detectability today: None at startup. `scripts/preflight.sh` validates `STRATEGIES_DIR` existence only, not log-dir ownership. No `tests/test_log_dirs_match_strategies.py` exists.

### Final
- Verdict: **VERIFIED**
- 1-line summary: "Hardcoded 4-strategy loop is the exact bug claimed; 6 of 11 live log dirs are `root:root` and at least s2 is demonstrably empty after 4 days."
- Action: Replace the loop body with overlay-glob autodiscovery (mirror `scripts/start.sh:60`). Add `tests/test_log_dirs_match_strategies.py` that diff's `strategies.d/*.yml` against the script's enumerated set and fails CI on drift. Backfill ownership immediately: `sudo chown -R "$MGR_UID:$MGR_GID" logs/s{2,3,4,5,7,8}*`.

---

## AUD-009 (A-04) — telegram-relay `CONFIG_DIR=/app/configs` not mounted
**Original:** HIGH · Adversarial · NUI / telegram-relay
**Trigger:** Operator `/strategy_config` (or any context-fetching) Telegram command for a strategy whose `metadata.config_*` rows are sparse.
**Blast radius:** `get_strategy_config` returns `{}` for 9 of 10 strategies; operator sees blank/wrong values.
**Verdict:** **VERIFIED**
**Severity after verification:** HIGH (unchanged)

### Source re-verification
- Cited: `ops/telegram-relay/queries.py:44` (CONFIG_DIR), `:552-554` (load_strategy_yaml early-return), `:503-522` (runtime-metadata fallback).
- Re-fetched (line 44):
  ```
  CONFIG_DIR  = os.environ.get("CONFIG_DIR", "/app/configs")
  ```
- Re-fetched (line 547-554, function start at 547 not 552):
  ```
  547  def _load_strategy_yaml(strategy_id: str, config_dir: str = CONFIG_DIR) -> dict:
  ...
  552      config_root = Path(config_dir)
  553      if not config_root.exists():
  554          return {}
  ```
- Re-fetched (lines 503-522) — `get_strategy_runtime_config` matches exactly.
- Match status: **EXACT** for the loaded behavior; the function-start line shifted by ~5 (SNIPPET_DRIFT, cosmetic).

### Architecture-doc cross-reference
- Doc: `docs/AUDIT_NT-V3_2026_05_20.md:287-310` (AUD-009 itself merges A-04 with N-C3) and `docs/sys_docs/OPERATIONS.md:48`
- Quote: "Strategy metadata is read from at least 7 places: PG `strategies`, PG `metadata`, manager-side SQLite `strategies`, manager-side SQLite `metadata`, strategy-side `cfg`, NUI client `register()` POST, telegram-relay YAML."
- Consistency: **SUPPORTS** — the master AUD-009 explicitly documents the 7-source spread and the unmounted-CONFIG_DIR failure mode.

### Execution relevance — reproduction attempt
- Method: enter the relay container; confirm `/app/configs` is missing; verify docker-compose has no bind for it; spot-check PG metadata counts to show the fallback "give up" branch returns `{}` for 9 of 10 strategies.
- Command 1: `docker exec nt-v3-telegram-relay ls /app/configs`
- Evidence: `ls: cannot access '/app/configs': No such file or directory`
- Command 2: `docker inspect nt-v3-telegram-relay --format '{{ range .Mounts }}{{ .Source }} -> {{ .Destination }}{{ "\n" }}{{ end }}'`
- Evidence (4 mounts; NO `/app/configs`):
  ```
  /home/neelesh/NT-V3/secrets/telegram_chat_id.secret -> /run/secrets/telegram_chat_id
  /home/neelesh/NT-V3/relay_state -> /relay_state
  /home/neelesh/NT-V3/secrets/pg_dsn.secret -> /run/secrets/pg_dsn
  /home/neelesh/NT-V3/secrets/telegram_bot_token.secret -> /run/secrets/telegram_bot_token
  ```
- Command 3 (verifies the fallback also yields tiny dicts): `psql -c "SELECT strategy_id, COUNT(*) FROM metadata WHERE key LIKE 'config_%' GROUP BY strategy_id ORDER BY strategy_id;"`
- Evidence (verbatim):
  ```
   at_v11_ho_binance_nt         |     7
   ns4dca_ctl_binance_nt        |     1
   s1_vd_binance_nt             |     1
   s1_vd_v12_bidir_binance_nt   |     1
   s2_zvwap_binance_nt          |     1
   s3_machete_v8b_binance_nt    |     1
   s4_ralli_v1_binance_nt       |     1
   s5_elliotv5ho_30m_binance_nt |     1
   s7_visiondonchand_binance_nt |     1
   s8_elliotv5ho_5m_binance_nt  |     1
  ```
- Also `docker-compose.yml:506-555` for `telegram-relay` shows only `./relay_state:/relay_state:rw` mount; `read_only: true` on the rootfs and no `STRATEGIES_DIR`/`CONFIG_DIR` bind.
- Reproduced? **MANIFESTS_NOW** — `_load_strategy_yaml` returns `{}` for every strategy because `Path('/app/configs').exists()` is False. The runtime-metadata fallback returns a 1-key dict for 9 of 10 strategies; only `at_v11_ho_binance_nt` has 7 rows.
- Detectability today: None. Function returns `{}` silently and the caller does no completeness check.

### Final
- Verdict: **VERIFIED**
- 1-line summary: "Container has no `/app/configs` mount; runtime fallback yields 1-key sparse configs for 9 of 10 strategies; matches the cited code path exactly."
- Action: Either bind `${STRATEGIES_DIR}:/app/configs:ro` in `docker-compose.yml:542-543` OR delete the YAML-reparse path entirely and converge on `metadata`/PG as the single canonical config source (the AUD-009 long-term fix).

---

## AUD-046 (A-05) — Binance instrument-load fan-out → -1003 storm
**Original:** HIGH · Adversarial · Wiring / Binance adapter
**Trigger:** Cold restart of ≥4 strategy containers within a 60s window.
**Blast radius:** "Currently firing" at audit time — `s4-ralli-v1`, `s1-vd-v12-bidir` unhealthy with -1003 zombie `TradingNode RUNNING` / engines disconnected.
**Verdict:** **VERIFIED**
**Severity after verification:** HIGH (unchanged; still firing 12+ hours later)

### Source re-verification
- Cited: `strategies/run.py:1012, 1024, 1036, 1048, 1123, 1162`
- Re-fetched (1011-1012):
  ```
  1011  if account == "futures":
  1012      provider = InstrumentProviderConfig(load_all=True)
  ```
- All six cited line numbers confirmed via grep — `InstrumentProviderConfig(load_all=True)` appears at 1012, 1024, 1036, 1048, 1123, 1162 (plus 1146 as a fallback).
- Match status: **EXACT**.

### Architecture-doc cross-reference
- Doc: `MEMORY.md` (this session) — feedback `feedback_pg_dsn_resolution.md` and `project_dynamic_universe_plan.md` cite S2/S3/S7/S8 as dynamic-universe strategies that should be `PG-discovered for S2/S3/S7/S8`.
- Quote (memory): "`universe:[]` → PG-discovered for S2/S3/S7/S8; S11 keeps explicit list."
- Consistency: **SUPPORTS** the fix proposal — dynamic-universe strategies need a sidecar/parquet pattern not `load_all=True`; the audit's `load_ids=` recommendation matches the dynamic-universe direction of travel.

### Execution relevance — reproduction attempt
- Method: enumerate unhealthy containers and grep live logs for the -1003 storm.
- Command 1: `docker ps --format '{{.Names}}\t{{.Status}}' | grep -E "s4-ralli|s1-vd-v12-bidir|ns4dca"`
- Evidence (verbatim):
  ```
  nt-v3-ns4dca-ctl        Up 13 hours (unhealthy)
  nt-v3-s4-ralli-v1       Up 5 hours (unhealthy)
  nt-v3-s1-vd-v12-bidir   Up 5 hours (unhealthy)
  ```
- Command 2: `docker logs --since 30m nt-v3-s4-ralli-v1 2>&1 | grep -iE "1003|too many"`
- Evidence (verbatim, abridged — same line repeats):
  ```
  [WARN] S4-RALLI-V1-BINANCE-NT.ExecClient-BINANCE: Cannot generate algo OrderStatusReports: {'code': -1003, 'msg': 'Too many requests; current limit of IP(92.96.40.138) is 6000 requests per minute. Please use the websocket for live updates to avoid polling the API.'}
  [ERROR] S4-RALLI-V1-BINANCE-NT.ExecClient-BINANCE: Cannot generate OrderStatusReport: {'code': -1003, ...}
  BinanceClientError({'code': -1003, ...})
  [ERROR] S4-RALLI-V1-BINANCE-NT.ExecEngine: Failed to generate order status reports: {'code': -1003, ...}
  ```
- Command 3: `docker logs --tail 50 nt-v3-s1-vd-v12-bidir`
- Evidence (verbatim, abridged):
  ```
  [ERROR] S1-VD-V12-BIDIR-BINANCE-NT.DataClient-BINANCE: Error running '_connect'
  BinanceClientError({'code': -1003, 'msg': 'Too many requests; ...'})
  [ERROR] S1-VD-V12-BIDIR-BINANCE-NT.ExecClient-BINANCE: Error on '_connect'
  BinanceClientError({'code': -1003, 'msg': 'Too many requests; ...'})
  [WARN] S1-VD-V12-BIDIR-BINANCE-NT.TradingNode: Timed out (120.0s) waiting for engines to connect and initialize
   Status
   ------
   DataEngine.check_connected() == False
   ExecEngine.check_connected() == False
  [INFO] S1-VD-V12-BIDIR-BINANCE-NT.TradingNode: RUNNING
  ```
- Reproduced? **MANIFESTS_NOW** — both `_connect` calls failed at boot, the TradingNode is in RUNNING state with both engines disconnected → exact "zombie TradingNode" failure mode the finding describes.
- Detectability today: Docker marks containers `(unhealthy)` and health-monitor strategy auto-discovery via `nautilus.monitor=true` will send Telegram alerts; but root cause requires log inspection — no metric surfaces "engines disconnected" explicitly.

### Final
- Verdict: **VERIFIED**
- 1-line summary: "Two strategy containers (s4-ralli-v1, s1-vd-v12-bidir) are zombies right now with `_connect` -1003 failures, ExecEngine/DataEngine disconnected, TradingNode RUNNING — exactly as the finding predicted."
- Action: Implement the cited fix — switch `load_all=True` to `load_ids=` populated from the strategy's universe list; for dynamic-universe strategies (S2/S3/S7/S8) hoist instrument loading into a shared sidecar that publishes `instruments.parquet`. Until then, sequence cold restarts with ≥30s gaps. Add a per-IP rate-budget metric.

---

## AUD-024 (A-06) — Bridge `_project_cache_to_pg` INSERT has no ON CONFLICT
**Original:** HIGH · Adversarial · DB / bridge race
**Trigger:** A fill event lands on `PgTradeWriter` (advisory-locked) and `NUIBridgeActor._project_cache_to_pg` (in-memory dedup only) within the same ~10s window.
**Blast radius:** Two `open` rows for the same `(strategy_id, symbol, pos_dir)` until bridge's next cycle closes one as `reconciled_duplicate`. Sizing/PnL fires with wrong totals.
**Verdict:** **VERIFIED** (structurally) with the BLAST RADIUS PARTIALLY MITIGATED by the live `uniq_live_trades_open` index found in A-01 verification.
**Severity after verification:** HIGH → **MEDIUM** (the DB-side partial unique index now prevents the duplicate-row outcome at insert time; the bridge will instead see a SQL error and rollback)

### Source re-verification
- Cited: `strategies/shared/nui_bridge_actor.py:3140-3169`
- Re-fetched (lines 3141-3169):
  ```
  3141  with self._pg_conn.cursor() as cur:
  3142      # 4a. Cache → PG: INSERT new, UPDATE qty drift
  3143      for key, payload in cache_index.items():
  3144          logical, direction = key
  3145          if key not in pg_index:        # in-memory check only
  3146              ...
  3151              cur.execute(
  3152                  """
  3153                  INSERT INTO live_trades
  3154                      (strategy_id, symbol, venue, side, pos_dir, ...)
  3155                  VALUES (%s, %s, 'BINANCE', %s, %s, ...,
  3160                          'open', 'cache_projected', now(), ...)
  3162                  """,
  3169              )
  ```
- `grep -n "ON CONFLICT" nui_bridge_actor.py` returns ON CONFLICT clauses only at lines 589, 4531, 5296, 5520 (metadata + instruments). **No `ON CONFLICT` exists on any `live_trades` INSERT** (3 INSERTs at 2830, 3153, 3697).
- Match status: **LINES_DIFFER** for the cited range (3140-3169 → INSERT actually at 3151-3169); the absence-of-ON-CONFLICT claim is **EXACT**.

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/ARCHITECTURE.md:654-664` (§4.1.G "Bridge↔canonical cross-writer reconciliation")
- Quote: "the bridge's `_project_cache_to_pg` runs a one-shot idempotent `UPDATE ... FROM \"position\"` at the start of every projection cycle. For any `live_trades` row where `status='open'`, `nt_position_id` is non-empty and not `-EXTERNAL`… the bridge projects the canonical close into WS-2."
- Consistency: **SUPPORTS** — the architecture explicitly relies on a *post-hoc reconciliation* loop to repair drift, not an at-insert-time guard. AUD-024's complaint that the SQL guard is absent is consistent with the design's "reconcile, don't prevent" posture but the audit is correct that a fresh fill in the duplicate window will materialise visibly before reconciliation.

### Execution relevance — reproduction attempt
- Method: static evidence only — the failure mode is a race that requires triggering a fill, which is write-forbidden under the read-only rule. Confirm both arms of the race:
  1. `pg_trade_writer.py:243-245` HAS `ON CONFLICT … DO NOTHING` ✓ (verified in A-01).
  2. `nui_bridge_actor.py:3153` HAS NO `ON CONFLICT` (verified by grep — only ON CONFLICT clauses are 589/4531/5296/5520, none on `live_trades`).
  3. The `uniq_live_trades_open` partial index IS live in PG (verified in A-01: `psql … "\di live_trades*"`).
- Command (verified in A-01): `psql -c "SELECT indexname FROM pg_indexes WHERE tablename='live_trades' AND indexname='uniq_live_trades_open'"` returns one row.
- Reproduced? **LATENT** with twist:
  - **Bug structure:** Confirmed — bridge will attempt INSERT without ON CONFLICT.
  - **Outcome:** Because the partial unique index IS present, a colliding bridge INSERT will fail at the SQL level with `duplicate key violates unique constraint "uniq_live_trades_open"` rather than silently inserting a duplicate row. The bridge's outer try/except (around `_project_cache_to_pg`) will catch and rollback. So the "two open rows" blast radius described in the finding is no longer reachable in production; instead, the failure mode mutates into "bridge projection cycle aborts and the legitimate qty-drift UPDATEs for OTHER positions in the same transaction also roll back".
- Detectability today: Bridge logs the rollback; no alert metric. The `reconciled_duplicate` post-hoc close path will still fire if a duplicate ever does materialise (legacy `NULL nt_position_id` rows are still allowed per AUD-026).

### Final
- Verdict: **VERIFIED** (structure) — but the secondary effect chain shifted because the index now exists.
- 1-line summary: "Bridge INSERT has no ON CONFLICT, but the live partial index now turns the original duplicate-row outcome into an at-INSERT SQL error and transaction rollback — same root bug, smaller blast radius."
- Action: AUD-024's proposed fix is still correct (`ON CONFLICT (strategy_id, symbol, pos_dir) WHERE status='open' DO NOTHING`) and should be unblocked since the index it depends on is now confirmed present. Add a bridge-side counter metric for "projection rollback due to unique violation" so the masked condition is observable.

---

## AUD-047 (A-07) — No shared-mixin signature snapshot test
**Original:** HIGH · Adversarial · Wiring / cross-repo contracts
**Trigger:** Any strategy author re-introduces the 2026-05-18 4-arg bug, or any future shared-mixin author silently changes signature.
**Blast radius:** All 7 strategies importing `sl_gate_mixin` (S2/S3/S4/S5/S7/S8 + demo); analogous risk on `position_metadata_mixin.register_pending_entry/exit`, `order_lifecycle_mixin.on_order_filled`.
**Verdict:** **VERIFIED**
**Severity after verification:** HIGH (unchanged)

### Source re-verification
- Cited: `strategies/shared/sl_gate_mixin.py:257` (signature) plus 7 call sites
- Re-fetched (line 257):
  ```
  257  def _sl_on_btc_bar(self, high: float, low: float) -> None:
  ```
- Re-fetched all 7 call sites (verbatim ripgrep output):
  ```
  S2/.../ZvwapStrategy_NT.py:414:            self._sl_on_btc_bar(float(bar.high), float(bar.low))
  S3/.../MacheteV8b_NT.py:447:                self._sl_on_btc_bar(float(bar.high), float(bar.low))
  S4/.../RalliV1_NT.py:434:        self._sl_on_btc_bar(high=high, low=low)
  S5/.../ElliotV5HO_30m_NT.py:669:        self._sl_on_btc_bar(high=high, low=low)
  S7/.../VisionDonchianChand_NT.py:862:            self._sl_on_btc_bar(h, lo)
  S8/.../ElliotV5HO_5m_NT.py:316:            self._sl_on_btc_bar(float(bar.high), float(bar.low))
  demo_strategy/DemoStrategy_NT.py:440:            self._sl_on_btc_bar(float(bar.high), float(bar.low))
  ```
- All 7 currently use 2 args. Audit's claim "all 2-arg, but no protection vs future breakage" is exactly right.
- Match status: **EXACT** for signature; **SNIPPET_DRIFT (cosmetic)** for call-site line numbers (audit cites :414, :447, :434, :669, :862, :316, :440 — these all match in the current tree).

### Architecture-doc cross-reference
- Doc: `Nautilus_Strategies/strategies/STRATEGY_ARCHITECTURE.md:1221-1234`
- Quote:
  ```
  6.4 `_sl_on_btc_bar` signature (2 args only)
  `SLGateMixin._sl_on_btc_bar(self, high: float, low: float) -> None` takes exactly
  **2 positional args** after `self`. Do not pass `volume` or `ts_event`.
  Pre-2026-05-18, S2/S3/S7/S8 all passed 4 args `(high, low, volume, ts_event)`.
  ```
- Consistency: **SUPPORTS** — the strategies-repo arch doc explicitly documents the 2-arg contract and references the 2026-05-18 4-arg incident as the historical example. But the documentation is a contract in *prose*, not in *tests*; there is no `test_shared_mixin_signatures.py` enforcing it.

### Execution relevance — reproduction attempt
- Method: search both repos for a signature-snapshot test that asserts on the introspected shape of `SLGateMixin._sl_on_btc_bar` (and the other named mixin methods).
- Command: `find /home/neelesh/Nautilus_Strategies /home/neelesh/NT-V3 -name "test_shared_mixin_signatures*" -not -path '*/data/*'`
- Evidence (verbatim): _(no output — no such file exists)_
- Also no `tests/` entry containing `inspect.signature(_sl_on_btc_bar)` or equivalent guard.
- Reproduced? **LATENT** — the bug class is real but unfired since the 2026-05-18 hotfix. The detection gap (no test, no pre-commit) is structural and would catch every reintroduction at PR time per the proposed fix.
- Detectability today: Crash on first BTC bar (DataEngine raises and is loud), but only after live deploy — exactly the failure-window the proposed test would close.

### Final
- Verdict: **VERIFIED**
- 1-line summary: "All 7 call sites are currently correct, but the contract lives only in prose at `STRATEGY_ARCHITECTURE.md:1221`; no test enforces it; the 2026-05-18 incident proves the regression is in-distribution."
- Action: Add `tests/test_shared_mixin_signatures.py` enumerating every public mixin method (`_sl_on_btc_bar`, `register_pending_entry`, `register_pending_exit`, `on_order_filled`, `NUIBridgeConfig.__init__`) and asserting `inspect.signature(...)` matches a frozen snapshot. Wire into pre-commit and CI. ~30 min effort.

---

## AUD-048 (A-08) — 76 silent `except ImportError` fallback sites
**Original:** MEDIUM · Adversarial · Architecture / import hygiene
**Trigger:** Any `.py` rename / `pip install` skip / container build mis-step in any of 76 sites.
**Blast radius:** Per-site varies; manager.py has 13 silent fallbacks (audit count); a single broken extraction means manager silently runs with degraded helpers.
**Verdict:** **VERIFIED** (with minor count drift)
**Severity after verification:** MEDIUM (unchanged)

### Source re-verification
- Cited: aggregate `grep -rn "except ImportError" /home/neelesh/NT-V3 --include="*.py" | grep -v "/nautilus_core/|__pycache__|/tests/" | wc -l` → 76.
- Re-run command: `grep -rn "except ImportError" /home/neelesh/NT-V3 --include="*.py" 2>/dev/null | grep -v "/nautilus_core/\|__pycache__\|/tests/\|/data/" | wc -l`
- Evidence (verbatim):
  ```
  76
  ```
- Per-file count for the top offender (`manager.py`) — `grep -c "except ImportError" nui/manager/manager.py`:
  ```
  17
  ```
- Match status: **EXACT** for the aggregate 76; **SNIPPET_DRIFT** on the per-file claim (audit said `manager.py: 13`, actual is 17 — the count has grown by 4 since the audit was written).

### Architecture-doc cross-reference
- Doc: `docs/AUDIT_NT-V3_2026_05_20.md:673-681` (master AUD-048 entry, summarising A-08)
- Quote: "Top 5 offenders: `nui/manager/manager.py` (13 sites), `nui/sdk/client.py` (8), `nui/sdk/pg_trade_writer.py` (4), `nui/sdk/pg_healer.py` (3), `ops/telegram-relay/queries.py` (3). At least 30 follow the dual-tier `.foo / foo` pattern from `manager.py:107-194`."
- Consistency: **SUPPORTS** the underlying pattern; the master's count list is now 4 sites stale at manager.py.

### Execution relevance — reproduction attempt
- Method: aggregate count via `grep` + spot-check the dual-tier pattern claim by reading `manager.py:107-194`.
- Verified earlier in A-02: manager.py lines 107-110 (`pg_trades`), 113-128 (auth), 131-134 (ui_assets), 137-146 (db), 149-162 (commands), 164-... all use the `.module / module` dual-tier pattern. Each silently falls through if the package-relative import fails.
- Reproduced? **LATENT** — no specific bug is firing today (all imports resolve via the second tier in the running containers); but the *class* is real and was load-bearing in A-02 (symbol_normalization) and A-01b (orphan tree consumption).
- Detectability today: None by design — these are silent fallbacks.

### Final
- Verdict: **VERIFIED**
- 1-line summary: "Aggregate count 76 confirmed exact; manager.py per-file count is now 17 (audit said 13); the pattern remains a structural footgun with at least one live confirmed instance (A-02)."
- Action: Per AUD-048 fix — pick one canonical import shape per service; remove the second tier or log a WARNING when fallback triggers. Add a CI lint rule (`ruff` custom rule or grep gate) prohibiting bare `except ImportError: pass`.

---

## AUD-001b (A-09) — Orphan `/home/neelesh/NT-V3/strategy_actor/shared/` tree
**Original:** MEDIUM · Adversarial · Architecture / dead code (subsumed by AUD-001)
**Trigger:** Any developer running `from strategy_actor.shared.X import Y` on dev host, or any new container that imports `strategy_actor`.
**Blast radius:** Consumer gets a v3.0.0-frozen version of 26 shared modules; silent behavioural divergence from production.
**Verdict:** **VERIFIED**
**Severity after verification:** MEDIUM (unchanged; subsumed by AUD-001)

### Source re-verification
- Cited: `ls /home/neelesh/NT-V3/strategy_actor/shared/`; git head `b2105e9` v3.0.0; three concrete consumers (`tests/test_nui_bridge_race_guard.py`, `examples/integration_example.py`, `nui/manager/manager.py:97`).
- Re-fetched directory listing:
  ```
  catalog_utils.py  circuit_breaker.py  custom_statistics.py  environment_loader.py
  futures_risk.py  gates.py  halt_detection_gate.py  hard_floor_stop.py
  __init__.py  lifecycle_preflight.py  log_truth.py  nui_bridge_actor.py
  order_lifecycle_mixin.py  position_id.py  position_metadata_mixin.py
  position_reconciler.py  position_recovery.py  risk_state.py  seq_recovery.py
  signing.py  sl_gate_mixin.py  state_persistence_mixin.py  symbol_normalization.py
  trade_logging.py  upnl_preflight.py  __pycache__
  ```
  (26 entries including `__init__.py` and `__pycache__` — matches the cited 26 files within ±1.)
- `git log --oneline -1 -- strategy_actor/shared/symbol_normalization.py` → `b2105e9 feat: v3.0.0 — initial production release` (verified).
- Match status: **EXACT**.

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/ARCHITECTURE.md:141-145`
- Quote: "`├── strategy_actor/` `│   └── shared/  ← 25 shared Python modules` `│       ├── nui_bridge_actor.py  ← THE integration point`"
- Consistency: **CONTRADICTS** — the architecture doc still presents this tree as canonical / "THE integration point". Either the doc is stale (most likely) or the tree is not actually orphan. The truth, per AUD-004, is that the live actor was moved to the strategies repo while this tree stayed at v3.0.0; the doc was not updated.

### Execution relevance — reproduction attempt
- Method: enumerate any in-repo `from strategy_actor.shared` imports to confirm the trap is reachable.
- Command: `grep -rln "from strategy_actor.shared\|import strategy_actor" /home/neelesh/NT-V3 --include="*.py" | grep -v "/data/\|__pycache__\|/strategy_actor/"`
- Evidence (verbatim):
  ```
  /home/neelesh/NT-V3/examples/integration_example.py
  /home/neelesh/NT-V3/tests/test_nui_bridge_race_guard.py
  /home/neelesh/NT-V3/nui/manager/manager.py
  ```
- All three cited consumers confirmed.
- From A-02 verification: inside `nt-v3-manager`, `from strategy_actor.shared.symbol_normalization import normalize_logical_symbol` → `ModuleNotFoundError: No module named 'strategy_actor'`. The orphan tree is NOT shipped into the container image; it only exists on the host filesystem. So the runtime risk is limited to dev-host / test-runner scenarios, not the production manager.
- Reproduced? **DEAD-CODE in production, LATENT on dev host.** Trap is reachable for any developer or test process running with `cwd=/home/neelesh/NT-V3/`.
- Detectability today: None — silent v3.0.0 divergence.

### Final
- Verdict: **VERIFIED**
- 1-line summary: "26 files frozen at v3.0.0 commit `b2105e9`; 3 in-repo consumers; container image does not ship the tree but dev-host imports still pick it up — the loaded gun is real."
- Action: Delete `/home/neelesh/NT-V3/strategy_actor/` (per AUD-001). Move `test_nui_bridge_race_guard.py` to the strategies repo where the real bridge lives. Re-point `examples/integration_example.py` at the canonical strategies-repo imports or delete the example. Update `ARCHITECTURE.md:141-145` to remove the tree from the diagram.

---

## AUD-050 (A-10) — `metadata` seed asymmetry; AT-V11 has 7 config rows, others 1
**Original:** MEDIUM · Adversarial · DB / metadata
**Trigger:** Operator queries `/strategy_config` via Telegram for any non-AT-V11 strategy.
**Blast radius:** All non-AT-V11 strategies — operator-visible config in Telegram is 1-row sparse vs 7-row full.
**Verdict:** **VERIFIED**
**Severity after verification:** MEDIUM (unchanged)

### Source re-verification
- Cited: `queries.py:582-585` (fallback chain), and the live psql count.
- Re-fetched (queries.py:578-585):
  ```
  578  def get_strategy_config(strategy_id: str, config_dir: str = CONFIG_DIR, **_legacy) -> dict:
  ...
  582      runtime_cfg = get_strategy_runtime_config(sid)
  583      if runtime_cfg:
  584          return runtime_cfg
  585      return _flatten_strategy_yaml_config(_load_strategy_yaml(sid, config_dir=config_dir))
  ```
- Match status: **EXACT** for cited lines.

### Architecture-doc cross-reference
- Doc: master `AUDIT_NT-V3_2026_05_20.md` AUD-009 + AUD-050 entries that explicitly thread this asymmetry through to the manager UI / Telegram UX.
- Quote (AUD-050): "Either standardize all strategies to publish ≥N keys to `metadata`, or remove the metadata-config path entirely and document where canonical strategy config lives (PG runtime registry vs YAML)."
- Consistency: **SUPPORTS** — both AUD-009 and AUD-050 treat the metadata-config publication contract as implicit/undocumented.

### Execution relevance — reproduction attempt
- Method: live psql count + enumerate AT-V11's 7 keys to confirm asymmetry shape.
- Command 1: `psql -c "SELECT strategy_id, COUNT(*) FROM metadata WHERE key LIKE 'config_%' GROUP BY strategy_id ORDER BY strategy_id;"`
- Evidence (verbatim, also captured in A-04):
  ```
   at_v11_ho_binance_nt         |     7
   ns4dca_ctl_binance_nt        |     1
   s1_vd_binance_nt             |     1
   ... (all others = 1)
  ```
- Command 2: `psql -c "SELECT key FROM metadata WHERE strategy_id='at_v11_ho_binance_nt' AND key LIKE 'config_%' ORDER BY key;"`
- Evidence (verbatim):
  ```
   config_account
   config_dry_run
   config_initial_equity
   config_max_long_trades
   config_max_short_trades
   config_timeframe
   config_venue
  ```
- Reproduced? **MANIFESTS_NOW** — the 7/1 asymmetry is live. Combined with A-04, the YAML fallback returns `{}` so the operator sees only the 1 sparse row for 9 of 10 strategies.
- Detectability today: None. Operator must compare across strategies to notice.

### Final
- Verdict: **VERIFIED**
- 1-line summary: "Live `metadata` counts confirm exactly the 7/1 asymmetry; AT-V11's 7 keys are: account, dry_run, initial_equity, max_long_trades, max_short_trades, timeframe, venue — none of these are present for any other strategy."
- Action: Per AUD-050 — standardise publication via a `BaseStrategy._publish_runtime_metadata()` helper that writes ≥7 keys, OR drop the metadata-config path entirely and route `/strategy_config` through the manager's PG-runtime-registry endpoint.

---

## AUD-049 (A-11) — `nui_commands` has 2 writers, no idempotency key
**Original:** MEDIUM · Adversarial · DB / command bus
**Trigger:** Operator issues a command via Telegram AND via manager web-UI within the same window.
**Blast radius:** Same command can be queued twice; SDK polls every 5s and dispatches whatever's `pending`.
**Verdict:** **VERIFIED**
**Severity after verification:** MEDIUM (unchanged)

### Source re-verification
- Cited: `ops/telegram-relay/commands_writer.py:109`, `nui/manager/manager.py:2275, :2656`
- Re-fetched (commands_writer.py:107-115):
  ```
  107  cur.execute(
  108      """
  109      INSERT INTO nui_commands
  110        (strategy_id, command, payload, issued_at, status)
  111      VALUES (%s, %s, %s, %s, 'pending')
  112      RETURNING id
  113      """,
  ```
- `grep -n "INSERT INTO nui_commands"`:
  ```
  ops/telegram-relay/commands_writer.py:109:                    INSERT INTO nui_commands
  nui/manager/manager.py:2275:            "INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status) "
  nui/manager/manager.py:2656:                INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status)
  ```
- Match status: **EXACT** for all 3 cited sites.

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/ARCHITECTURE.md` (general command-bus references); no specific section asserts an idempotency contract.
- Quote: (no direct quote — the architecture doc is silent on command-bus deduplication semantics)
- Consistency: **NEUTRAL** — no contract documented to violate or uphold.

### Execution relevance — reproduction attempt
- Method: dump live PG schema for `nui_commands` to confirm no unique constraint / idempotency column exists.
- Command: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "\d nui_commands"`
- Evidence (verbatim, abridged):
  ```
  Indexes:
    "nui_commands_pkey" PRIMARY KEY, btree (id)
    "idx_nui_commands_strategy_status" btree (strategy_id, status)
  ```
  (no UNIQUE index; no `op_id` column; no `payload_hash`)
- Reproduced? **LATENT** — the bug class is real; no actual duplicate has been triggered today (would need a writer to issue the same command twice).
- Detectability today: None. Strategy SDK simply dispatches whatever is `pending`. Operator would have to inspect `nui_commands` for duplicates after the fact.

### Final
- Verdict: **VERIFIED**
- 1-line summary: "3 INSERT sites confirmed; schema has no unique constraint and no idempotency column; duplicate-issue is admitted without warning."
- Action: Per AUD-049 — add `op_id TEXT` with `UNIQUE … WHERE status IN ('pending','processing')`. Have both writers compute `op_id = hash((strategy_id, command, sorted(payload), window_seconds))`. ~30 min schema work + ~30 min in each writer.

---

## AUD-052 (A-12) — `_TEMPLATE_DO_NOT_RUN.yml.example` rename footgun
**Original:** LOW · Adversarial · Wiring / start.sh
**Trigger:** Developer copies `_TEMPLATE_DO_NOT_RUN.yml.example` to `_TEMPLATE_DO_NOT_RUN.yml` for editing.
**Blast radius:** Docker compose tries to bring up template service referencing `strategies/TEMPLATE/` which doesn't exist → loud crash on bring-up.
**Verdict:** **VERIFIED**
**Severity after verification:** LOW (unchanged)

### Source re-verification
- Cited: `scripts/start.sh:60-63`
- Re-fetched (lines 58-63):
  ```
  58  shopt -s nullglob
  59  OVERLAYS=()
  60  for f in strategies.d/*.yml; do
  61    COMPOSE_ARGS+=(-f "$f")
  62    OVERLAYS+=("$(basename "$f")")
  63  done
  ```
- Confirms `*.yml` glob — `.yml.example` is excluded by the suffix, but any rename to `*.yml` will be picked up.
- File exists: `ls strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example` → present.
- Match status: **EXACT**.

### Architecture-doc cross-reference
- Doc: `strategies.d/README.md` (referenced in the master report's checklist C4) and master `AUDIT_NT-V3_2026_05_20.md:723-727` (AUD-052 entry merged with W-14 wiring footgun).
- Quote (master AUD-052): "Move template to `strategies.d/_examples/` subdir (not globbed). Or rename to `TEMPLATE.yml.disabled`."
- Consistency: **SUPPORTS** the fix proposal.

### Execution relevance — reproduction attempt
- Method: static — verify the glob shape and the existence of the trap file. Triggering would require an actual rename + `start.sh` run, which is write-action and out of scope.
- Reproduced? **LATENT** — failure mode is real and one rename away; severity is LOW because compose would fail-fast loud (referenced strategy directory missing).
- Detectability today: Loud (compose exit-1 if `strategies/TEMPLATE/` doesn't exist).

### Final
- Verdict: **VERIFIED**
- 1-line summary: "Glob globs `*.yml`; one rename of the `.example` suffix arms the trap; failure mode is loud not silent → LOW severity confirmed."
- Action: Per AUD-052 — move to `strategies.d/_examples/` subdir or rename to `*.yml.disabled`.

---

## AUD-051 (A-13) — `strategies` PG row health drift vs Docker
**Original:** LOW · Adversarial · NUI / health-monitor
**Trigger:** Container goes unhealthy but SDK heartbeat continues (or stops differently).
**Blast radius:** Dashboard shows different status than ops would expect → MTTR increases.
**Verdict:** **VERIFIED**
**Severity after verification:** LOW (unchanged; cosmetic signal asymmetry, no data integrity impact)

### Source re-verification
- Cited: live state of `nt-v3-ns4dca-ctl` and the audit's note that "PG row says `offline` (last_heartbeat 88_000s stale) — a self-correction did fire — but the container is still up".
- Re-fetched (db.py:254-283) — `_derive_strategy_health` reads only PG row fields (status, last_heartbeat, last_data_ts, registered_at, poll_interval_s); no docker calls anywhere in the derivation.
- Match status: **EXACT** for the architectural observation (PG-only signal source).

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/OPERATIONS.md` (health-monitor + strategy lifecycle) — no documented contract that PG `strategies.status` and Docker container health are unified.
- Quote: (no specific quote; the docs treat them as parallel signals)
- Consistency: **NEUTRAL** — the asymmetry is undocumented but also un-prohibited.

### Execution relevance — reproduction attempt
- Method: compare live docker status with live PG status for `ns4dca_ctl_binance_nt`.
- Command 1: `docker ps --filter name=nt-v3-ns4dca-ctl --format '{{.Names}} {{.Status}}'`
- Evidence (verbatim):
  ```
  nt-v3-ns4dca-ctl Up 13 hours (unhealthy)
  ```
- Command 2: `psql -c "SELECT id, status, mode, last_heartbeat FROM strategies WHERE id LIKE 'ns4dca%';"`
- Evidence (verbatim):
  ```
            id           | status  | mode |   last_heartbeat
   ----------------------+---------+------+--------------------
    ns4dca_ctl_binance_nt | offline | demo | 1779252319.2150478
  ```
- Reproduced? **MANIFESTS_NOW** — Docker says `(unhealthy)`, PG row says `offline`. The two are mechanistically different ("unhealthy" = healthcheck failing now; "offline" = self-correction from stale heartbeat). Both signal "something is wrong" but the dashboard does NOT show `unhealthy` because `_derive_strategy_health` doesn't read Docker.
- Detectability today: Partial. health-monitor alerts on `unhealthy`; dashboard reads PG row only. They don't reconcile.

### Final
- Verdict: **VERIFIED**
- 1-line summary: "Live drift confirmed on `nt-v3-ns4dca-ctl` (Docker=unhealthy, PG=offline); `_derive_strategy_health` reads only PG row, never Docker."
- Action: Per AUD-051 — `_derive_strategy_health` should union PG status + Docker health (manager already has `DOCKER_HOST`). Single source of truth for operator dashboards.

---

## Verdict Matrix

| AUD-### | A-## | Title (short) | Match | Doc xref | Reproduction | Verdict | Sev Δ |
|---------|------|---------------|-------|----------|--------------|---------|-------|
| AUD-020 | A-01 | `uniq_live_trades_open` missing | EXACT (code), SNIPPET_DRIFT (except line) | SUPPORTS | NO (index PRESENT in live PG) | **REFUTED** | CRITICAL → INFO |
| AUD-001 | A-02 | symbol_normalization triple-fallback | EXACT (try/except), SNIPPET_DRIFT (map lines) | CONTRADICTS (ARCH still lists orphan) | LATENT (chain fires; 1000WHY input not actually mis-normalized) | **PARTIALLY-VERIFIED** | CRITICAL → HIGH |
| AUD-037 | A-03 | setup-host-dirs.sh 4-strategy hardcode | EXACT | NEUTRAL | **MANIFESTS_NOW** (6/11 dirs `root:root`; s2 empty) | **VERIFIED** | CRITICAL |
| AUD-009 | A-04 | telegram-relay CONFIG_DIR not mounted | EXACT (CONFIG_DIR line), SNIPPET_DRIFT (fn start) | SUPPORTS | **MANIFESTS_NOW** (no `/app/configs`; 9/10 sparse configs) | **VERIFIED** | HIGH |
| AUD-046 | A-05 | Binance -1003 storm | EXACT | SUPPORTS | **MANIFESTS_NOW** (s4-ralli-v1 + s1-vd-v12-bidir zombie) | **VERIFIED** | HIGH |
| AUD-024 | A-06 | Bridge INSERT no ON CONFLICT | LINES_DIFFER (3140→3151), absence EXACT | SUPPORTS | LATENT (index now catches it as SQL error) | **VERIFIED** | HIGH → MED |
| AUD-047 | A-07 | No `_sl_on_btc_bar` signature test | EXACT (all 7 sites) | SUPPORTS | LATENT (contract in prose only) | **VERIFIED** | HIGH |
| AUD-048 | A-08 | 76 silent `except ImportError` | EXACT (76); SNIPPET_DRIFT (manager.py now 17 not 13) | SUPPORTS | LATENT (class real; A-02 is live instance) | **VERIFIED** | MED |
| AUD-001b | A-09 | `/strategy_actor/shared/` orphan | EXACT | CONTRADICTS (ARCH still lists tree) | DEAD-CODE in container; LATENT on dev host | **VERIFIED** | MED |
| AUD-050 | A-10 | metadata seed asymmetry 7/1 | EXACT | SUPPORTS | **MANIFESTS_NOW** (7/1 split confirmed live) | **VERIFIED** | MED |
| AUD-049 | A-11 | `nui_commands` 2 writers no idempotency | EXACT (3 INSERT sites) | NEUTRAL | LATENT (no unique index, no op_id) | **VERIFIED** | MED |
| AUD-052 | A-12 | `_TEMPLATE_DO_NOT_RUN.yml.example` rename trap | EXACT | SUPPORTS | LATENT (one rename arms it; loud failure) | **VERIFIED** | LOW |
| AUD-051 | A-13 | PG row vs Docker health drift | EXACT (db.py:254 reads PG only) | NEUTRAL | **MANIFESTS_NOW** (ns4dca: Docker=unhealthy, PG=offline) | **VERIFIED** | LOW |

### Totals (by 4-state verdict)

| Verdict | Count | Findings |
|---------|-------|----------|
| VERIFIED | 11 | A-03, A-04, A-05, A-06, A-07, A-08, A-09, A-10, A-11, A-12, A-13 |
| PARTIALLY-VERIFIED | 1 | A-02 |
| DOWNGRADED | 0 | (severity Δ noted in "Sev Δ" column; A-02 and A-06 lowered while remaining structurally valid) |
| REFUTED | 1 | A-01 |
| **Total** | **13** | |

### MANIFESTS_NOW (firing in production right now)
1. **AUD-037 (A-03)** — `setup-host-dirs.sh` 4-strategy hardcode; 6/11 strategy log dirs `root:root`; `logs/s2-zvwap-strategy/` empty after 4 days of runtime.
2. **AUD-009 (A-04)** — telegram-relay `/app/configs` not mounted; `_load_strategy_yaml` returns `{}` for every strategy; 9/10 strategies have 1-key sparse PG metadata.
3. **AUD-046 (A-05)** — Binance -1003 rate-limit storm; `s4-ralli-v1` and `s1-vd-v12-bidir` are zombies (TradingNode RUNNING, both engines disconnected).
4. **AUD-050 (A-10)** — `metadata` seed asymmetry: AT-V11 has 7 config rows; the other 9 strategies have 1 each. Operator-visible diff.
5. **AUD-051 (A-13)** — `nt-v3-ns4dca-ctl` Docker `(unhealthy)` while PG `strategies.status='offline'`; signal asymmetry on the live dashboard.

(5 findings manifest live; the prompt asked for "the 3 most firing" — the top three in operational impact are A-05 zombie containers, A-03 silent log loss, and A-04 broken Telegram /strategy_config.)

### DOWNGRADED severity (kept VERIFIED but lower severity)
- **A-01 → REFUTED** (CRITICAL → INFO): index IS present in production.
- **A-02 → PARTIALLY-VERIFIED** (CRITICAL → HIGH): triple-fallback IS load-bearing, but the specific 1000WHY/1000X miscall claim is not reachable — prefix-strip handles it correctly.
- **A-06 → VERIFIED** (HIGH → MED): bridge INSERT has no ON CONFLICT, but the live partial index now turns the original "two open rows" outcome into a transaction-rollback (smaller blast radius).

### REFUTED
- **AUD-020 (A-01)** — `uniq_live_trades_open` IS present in live PG (12 indexes including the partial unique one). The audit-time snapshot ("MISSING") no longer holds; the failure precondition cannot fire.

---

End of A6 verification annex.
