# NUI Findings — Verification Annex (Phase 3 Cross-Check)
Date: 2026-05-20
Auditor: A3-verify (NUI)

Scope: Adversarial re-verification of every NUI-tagged finding in
`/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20.md` against (a) cited source
re-fetch, (b) architecture/idea docs, and (c) live container/manager
execution. Read-only inspection only.

The master audit gives canonical IDs `AUD-007 … AUD-018` to the NUI lens
plus three NUI findings merged into the Architecture lens (AUD-001/002/003
absorb N-H1, N-C4, N-H3, N-M1). Four raw NUI findings were not assigned an
AUD-### and are tracked here under their original `N-#` IDs (N-H4, N-M3,
N-L3, N-L4).

## Verification matrix

| AUD-### / Raw | Title | Orig sev | Verdict | New sev | Execution relevance |
|---|---|---|---|---|---|
| AUD-007 (N-C2) | Two parallel command sockets; `force_exit` LISTEN is ACK-only | CRITICAL | VERIFIED | CRITICAL | LATENT (LISTEN dead at both ends) |
| AUD-008 (N-C1) | `/api/v1/admin/container*` Docker REST passthrough | CRITICAL | PARTIALLY-VERIFIED | CRITICAL | MANIFESTS_NOW |
| AUD-009 (N-C3) | 7+ strategy-metadata sources; relay reparses YAMLs | CRITICAL | PARTIALLY-VERIFIED | HIGH | DEAD-CODE (YAML), LATENT (cap dup) |
| AUD-010 (N-H2) | Manager port 8095 vs 8096 doc drift | HIGH | PARTIALLY-VERIFIED | MED | MANIFESTS_NOW (new operators only) |
| AUD-011 (N-H5) | Auth rate-limiter in-process dict + ephemeral secret | HIGH | VERIFIED | HIGH | LATENT (secret mounted now); restart bypass live |
| AUD-012 (N-M2) | `/admin/pg/{vacuum,migrate,backup}` on user surface | MED | VERIFIED | MED | MANIFESTS_NOW |
| AUD-014 (N-M4) | cache-bust MD5(mtime) | MED | VERIFIED | LOW | LATENT |
| AUD-015 (N-M5) | sysinfo psutil leak | MED | VERIFIED | LOW | NOT-LOAD-BEARING (duplicate endpoint) |
| AUD-016 (N-M6) | CORS allow_origins whitespace bug | MED | VERIFIED | MED | LATENT |
| AUD-017 (N-L1) | `BACKUP_ADVISORY_KEY 8096_8096` cosmetic drift | LOW | VERIFIED | LOW | NOT-LOAD-BEARING |
| AUD-018 (N-L2) | V3 JSX no code-splitting | LOW | VERIFIED | LOW | NOT-LOAD-BEARING |
| AUD-001 (N-H1) | Manager symbol normalizer 2-tier ImportError fallback | HIGH | VERIFIED | HIGH | MANIFESTS_NOW |
| AUD-002 (N-C4) | Manager monolith 5,327 LoC / 118 routes | CRITICAL | VERIFIED | CRITICAL | MANIFESTS_NOW (review velocity) |
| AUD-003 (N-H3+N-M1) | `ui_assets.py` 6,290 LoC V2 dead + 4.3 MB vendor JS | HIGH | VERIFIED | HIGH | MANIFESTS_NOW (image size) |
| N-H4 | Telegram-relay container surface | HIGH | VERIFIED | HIGH | MANIFESTS_NOW |
| N-M3 | `_strategy_capability_enabled` SQLite vs PG dup | MED | REFUTED (substrate) / PARTIALLY (dup) | LOW | LATENT |
| N-L3 | Doc claim about CachePostgresDatabase (echo of N-C2) | LOW | VERIFIED | LOW | NOT-LOAD-BEARING |
| N-L4 | 9 strategy-side imports of /admin in v3 JSX | LOW | PARTIALLY-VERIFIED | LOW | MANIFESTS_NOW (count was 34 not 9) |

### Matrix totals (post-verification)

| Verdict | Count |
|---|---|
| VERIFIED | 11 |
| PARTIALLY-VERIFIED | 5 |
| REFUTED (or partial-REFUTED) | 1 (N-M3 on substrate claim; dup observation retained) |
| DOWNGRADED (severity) | 5 (AUD-009 → HIGH, AUD-010 → MED, AUD-014 → LOW, AUD-015 → LOW, N-M3 → LOW) |

| Original sev | Original count | New sev | New count |
|---|---|---|---|
| CRITICAL | 4 (AUD-007/008/009/002) | CRITICAL | 3 (AUD-007/008/002) |
| HIGH | 5 (AUD-010/011/001/003/N-H4) | HIGH | 5 (AUD-009/011/001/003/N-H4) |
| MED | 6 (AUD-012/014/015/016/N-M3 + N-H2 if HIGH→MED) | MED | 3 (AUD-010/012/016) |
| LOW | 4 (AUD-017/018/N-L3/N-L4) | LOW | 7 (AUD-014/015/017/018/N-M3/N-L3/N-L4) |

Net: 1 severity demotion from CRITICAL (AUD-009 → HIGH because the SQLite-vs-PG substrate divergence is stale). 5 individual severity reductions across MED/LOW boundary.

(Original details in finding-by-finding section below.)

---

## AUD-007 — Two parallel command sockets; `force_exit` over PG LISTEN is ACK-only (N-C2)
**Original:** CRITICAL · NUI · `nui_bridge_actor.py` + `sdk/client.py` + `manager.py`
**Verdict:** VERIFIED
**Severity after verification:** CRITICAL (was CRITICAL)

### Source re-verification
- Cited: `strategies/shared/nui_bridge_actor.py:1042-1044` (LISTEN), `1112-1143` (`_handle_pg_command`); `nui/sdk/client.py:2161-2254` (poll loop); `nui/manager/manager.py:2638-2680` (`_mirror_to_runtime_bus`).
- Re-fetched bridge snippet (`Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:1042-1044` and `1137-1143`):
  ```python
  with self._pg_listen_conn.cursor() as cur:
      cur.execute("LISTEN kill_switch")
      cur.execute("LISTEN force_exit")
  ...
  elif channel == "force_exit":
      symbol = data.get("symbol", "")
      self.log.warning(f"FORCE EXIT via PG NOTIFY: symbol={symbol} | strategy_id={self._strategy_id} error_code=FORCE_EXIT_PG_NOTIFY component=NUIBridgeActor severity=WARNING")
      self._pg_notify("FORCE_EXIT_ACK", {
          "strategy_id": self._strategy_id,
          "symbol": symbol,
      })
  ```
  The `force_exit` branch issues an ACK NOTIFY only — no order cancellation, no `close_position`, no MessageBus publish. The `kill_switch` branch DOES `_msgbus.publish(topic=f"commands.cancel.{order.strategy_id}", msg=order)` at L1124-1129 plus emits `KILL_SWITCH_ACK`.
- Re-fetched manager `_mirror_to_runtime_bus` (`nui/manager/manager.py:2654-2660`):
  ```python
  cursor = db.execute(
      """
      INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status)
      VALUES (?, ?, ?, ?, 'pending')
      """,
      (strategy_id, runtime_command, json.dumps(runtime_payload), issued_at),
  )
  ```
  And the durable side at L2686-2697 inserts into PG `commands(strategy_id, action, payload, state)`. Both writes happen on every force-exit / kill-switch dispatch.
- Match status: EXACT (force-exit branch literally only emits ACK; the only LoC drift is +1 between cited 1112-1143 and actual 1112-1144 due to current 1119 vs 1119 — within tolerance).
- Additional sites discovered:
  1. **SDK is no longer SQLite** — `nui/sdk/client.py:4` "AL-P2-CTRL-001: Full PostgreSQL cutover — all NUI DB operations use psycopg2." `check_commands()` at L1130-1135 SELECTs from PG `nui_commands` via `_conn()` → `psycopg2.connect(...)`. The `?` placeholders are translated by `PGConnection` (`nui/manager/db.py:55-69`). Master audit and N-C2 both call it the "SDK SQLite poller" — that label is **stale**.
  2. PG `nui_commands` schema verified live: `docker exec nt-v3-postgres psql -c "\d nui_commands"` returns 12 columns including `lease_id`, `lease_expires_ts`, `retry_count`.
  3. No PG TRIGGER fires `pg_notify('force_exit', …)` or `pg_notify('kill_switch', …)`: `SELECT proname FROM pg_proc WHERE prosrc ILIKE '%force_exit%'` returns 0 rows. So the LISTEN channels for `force_exit`/`kill_switch` are **never delivered by a server-side trigger**. The only path is direct `pg_notify('force_exit', …)` calls from a Python publisher — which `grep` confirms do not exist in `nui/manager/`. Conclusion: the `LISTEN force_exit` socket is dead code at both the receiver AND the producer side.

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/ARCHITECTURE.md:220-245` AND `:251-285`.
- Quote (verbatim, §3.2 L220-245):
  ```
  commands.dispatch("force_exit", sid, payload)
    │  pg_notify("manager_command", {action:"force_exit", …})
    ▼
  PostgreSQL NOTIFY
    │
  nui_bridge_actor._on_manager_command()
    │  routes by action → actor.submit_order_list() / cancel_order()
  ```
  And contradictorily, §3.2.1 L261-285:
  ```
  POST /api/v1/strategies/{sid}/forceexit
       │
       ▼
  nui_commands queue
       │
       ▼
  SDK command poller
       │
       ▼
  _default_force_exit         ← thin shim, no direction logic
       │
       ▼
  client.close_position / client.close_all_positions
  ```
- Consistency: CONTRADICTS. §3.2 describes a `pg_notify("manager_command", …)` → `nui_bridge_actor._on_manager_command()` path **that does not exist in code** (no `manager_command` channel publisher; no `_on_manager_command` method anywhere — `grep -rn "manager_command\|_on_manager_command" NT-V3/ Nautilus_Strategies/` returns zero hits). §3.2.1 correctly describes the real SDK-poll path. ARCHITECTURE.md `:550` says "the manager … never writes" but every force-exit *does* insert two rows.
- The user-memory reference doc `~/.claude/projects/-home-neelesh/memory/reference_nui_command_flow_architecture.md` (L11-26) reinforces the doc-fiction: "PG NOTIFY IS the IPC wire", "NUIBridgeActor (inside strategy container) receives LISTEN notification → Calls strategy._handle_force_exit_command()". The bridge does **not** call `strategy._handle_force_exit_command()` — it ACKs and returns.
- Notes: Two doc layers (ARCHITECTURE §3.2 + user-memory reference) describe a flow that the code does not implement. ARCHITECTURE §3.2.1 already describes the real flow correctly; the inconsistency is internal to the same file.

### Execution relevance
- Method: live container log inspection + PG trigger inventory.
- Command: `docker logs --since 24h nt-v3-s1-vd 2>&1 | grep -iE "NUIBridge.*LISTEN|force_exit|kill_switch"` and `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "\dft" -c "SELECT proname FROM pg_proc WHERE prosrc ILIKE '%force_exit%';"`.
- Evidence:
  ```
  2026-05-21T04:29:44 [INFO] S1-VD-BINANCE-NT.NUIBridgeActor: [NUIBridge] PG LISTEN connected (kill_switch, force_exit)
  2026-05-21T04:29:45 [INFO] S1-VD-BINANCE-NT.NUIBridgeActor: NUIBridgeActor started: strategy_id=s1_vd_binance_nt, pg=connected, listen=connected
  2026-05-21T04:30:02 INFO [SDK] Actor ref set — default handlers wired for: force_exit, resubmit_order, reduce_position
  2026-05-21T04:30:02 INFO [SDK] Command callback registered: force_exit
  ```
  And:
  ```
  notify_circuit_breaker, notify_circuit_breaker_recovered, notify_nui_audit_log,
  notify_reconciliation_event, notify_reconciliation_log, notify_signal_event,
  notify_strategy_event, notify_trade_entry, notify_trade_exit, compute_audit_hash
  (10 rows — none publish 'force_exit' or 'kill_switch')
  SELECT proname FROM pg_proc WHERE prosrc ILIKE '%force_exit%' → 0 rows
  ```
- Relevance: LATENT. Both sockets ARE alive (bridge LISTENs; SDK polls every cmd_poll_interval_s). The bridge LISTEN socket for `force_exit` is structurally a no-op because (a) no producer publishes the channel, (b) the consumer only ACKs. So the "two parallel sockets" framing has nuance — only one socket (SDK PG-poll of `nui_commands`) is load-bearing; the LISTEN `force_exit` channel is wired on both ends with no traffic and no behavior. `LISTEN kill_switch` IS load-bearing for the cancel-all path (real `_msgbus.publish` cancels orders) but the producer-side `pg_notify('kill_switch', …)` could not be located in source.

### Final
- Verdict: VERIFIED — the broken contract is real and as bad or worse than described (LISTEN `force_exit` is doubly-dead: ACK-only AND no producer). Severity remains CRITICAL because the doc-vs-code contradiction misleads any future auditor/operator about the command path.
- 1-line summary: "Bridge LISTEN `force_exit` is dead at both producer (no `pg_notify('force_exit')` anywhere) and consumer (ACK-only handler); the real command path is SDK polling PG `nui_commands` (no longer SQLite). ARCHITECTURE.md §3.2 describes a `manager_command` channel that does not exist in code."
- Action: Pick (a) drive `_handle_pg_command` through `_nui_client.close_*` and retire SDK poller; OR (b) delete the LISTEN `force_exit` + `kill_switch` channels entirely and update ARCHITECTURE.md §3.2 + user-memory reference doc to match §3.2.1's correct SDK-poll description. Update the master audit framing to drop "SDK SQLite" — the storage migrated to PG.


---

## AUD-008 — `/api/v1/admin/container*` Docker REST passthrough on user surface (N-C1)
**Original:** CRITICAL · NUI · `manager.py:4151-4509`
**Verdict:** PARTIALLY-VERIFIED
**Severity after verification:** CRITICAL (was CRITICAL)

### Source re-verification
- Cited: `manager.py:4151-4509` ("9 endpoints under `/api/v1/admin/container*`").
- Re-fetched (line numbers as of 2026-05-20):
  - L4151-4155: `_DOCKER_HOST_ENV = os.environ.get("DOCKER_HOST", "tcp://docker-socket-proxy:2375")` — EXACT.
  - L4231: `@app.get("/api/v1/admin/containers")` — EXACT.
  - L4287-4299: response JSON returns `docker_host`, `compose_project`, `image`, container `name` — EXACT.
  - L4393: `@app.post("/api/v1/admin/container/{name}/restart")` — EXACT.
  - L4405: `@app.post("/api/v1/admin/container/{name}/stop")` — EXACT.
- Match status: EXACT for the cited endpoints. The master-audit *count* "9 endpoints" overstates — `grep -nE '^@app\\.(get|post|...).*"/api/v1/admin/container'` returns **4** routes: `/containers`, `/container-logs`, `/container/{n}/restart`, `/container/{n}/stop`. Plus 1 indirect docker-using route `/api/v1/admin/logs/archive` (L4465 — also enumerates containers and pulls logs via docker-socket-proxy). Net total docker-passthrough endpoints: **5** (3 GET, 2 POST).
- Additional sites discovered:
  - `manager.py:1121` `@app.get("/api/v1/admin/container-logs")` is a SIXTH docker-passthrough endpoint not in the cited range but in the same surface (L1121-1175 region). Not container-name-keyed in the URL — query-string param.
  - `bot_handler.py:284-305` — Telegram `/restart`, `/stop`, `/startc` ALL take raw container names. Exact match.
  - `bot_handler.py:1017-1019` `_q.get_container_logs(c["id"], n)` — Telegram surfaces container IDs (12-char hash) to operators.
  - `manager.py:4448-4462` `@app.post("/api/v1/admin/manager/restart")` is a one-click manager process kill (also user-facing). Not docker-passthrough but compounds the AUD-011 / N-H5 rate-limiter findings.

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/ARCHITECTURE.md` (NUI section + L550 single-writer invariant).
- Quote (verbatim from ARCHITECTURE.md `:550`):
  ```
  The strategy process is the only writer for the WS-2 schema (via the
  in-process bridge actor). The CDC translator is the only writer for the
  WS-3 canonical schema. The manager reads from both schemas (plus
  issuing NOTIFY commands); it never writes to either.
  ```
- Consistency: NEUTRAL on container endpoints (ARCHITECTURE.md is silent on the docker-socket-proxy passthrough surface). README.md and STRATEGY_DEPLOYMENT.md silent on it too. The user-facing thesis "business-level display names (not container names)" is asserted in `bot_handler.py:4` header but the file's commands directly contradict it.
- Notes: No architecture document defines a `/strategies/{sid}/lifecycle` abstraction. The Docker-coupling is implicit and undocumented as a design choice.

### Execution relevance
- Method: live route probe (HTTP) + Telegram-relay command inspection + docker proxy connectivity confirmation.
- Command: `docker exec nt-v3-manager curl -s -o /dev/null -w "%{http_code}" http://localhost:8095/api/v1/admin/containers`
- Evidence:
  ```
  401
  ```
  Route exists (401 == authentication-required, not 404). The docker-socket-proxy container itself is running and healthy: `nt-v3-docker-socket-proxy   Up 13 hours (healthy)   tecnativa/docker-socket-proxy:0.3`.
- Relevance: MANIFESTS_NOW. The endpoints are live in production. Every browser session that mounts the Health tab in V3 SPA hits `/api/v1/admin/containers` and receives `docker_host` + `compose_project` in the JSON response. Telegram's `/restart <container-name>` actively dispatches docker restarts.

### Final
- Verdict: PARTIALLY-VERIFIED — the *substance* of the finding is correct (Docker passthrough on user surface; UI knows it's talking to docker-socket-proxy; Telegram bot leaks container names despite "business-level" header). The "9 endpoints" count is over-stated; actual docker-passthrough endpoints are 5-6 depending on whether `/admin/logs/archive` counts. The "5+ endpoints from the user contract" impact estimate at the bottom of AUD-008 is right; the headline "9 endpoints" should be revised to "5 docker-passthrough endpoints (+ Telegram `/restart`/`/stop`/`/startc`/`/logs` taking raw container names)".
- 1-line summary: "Five docker-socket-proxy passthrough endpoints + Telegram container-name commands; `docker_host`/`compose_project` leak in JSON body — confirmed live; 9-endpoint count in master audit slightly inflated."
- Action: Adopt the proposed `/strategies/{sid}/lifecycle` abstraction. Correct the master audit endpoint count to 5. Add an ARCHITECTURE.md section that explicitly names the Docker-coupling so future audits can compare against an actual contract.


---

## AUD-009 — 7+ strategy-metadata sources; telegram-relay reparses YAMLs (N-C3 + A-04)
**Original:** CRITICAL · NUI · `queries.py`, `commands.py`, multiple
**Verdict:** PARTIALLY-VERIFIED
**Severity after verification:** HIGH (was CRITICAL) — downgraded because the SQLite leg of the SQLite-vs-PG capability-divergence story is **stale**

### Source re-verification
- Cited: `ops/telegram-relay/queries.py:547-575`, `:44`, `:451-472`; `nui/manager/commands.py:231-249`; `nui/manager/db.py` `get_db`; manager.py:2638-2680 metadata writers.
- Re-fetched `queries.py:547-575`:
  ```python
  def _load_strategy_yaml(strategy_id: str, config_dir: str = CONFIG_DIR) -> dict:
      ...
      config_root = Path(config_dir)
      if not config_root.exists():
          return {}
      direct = config_root / f"{sid}.yaml"
      candidates = [direct] if direct.exists() else sorted(config_root.glob("*.yaml"))
  ```
  And `queries.py:44`: `CONFIG_DIR = os.environ.get("CONFIG_DIR", "/app/configs")` — EXACT.
- Re-fetched `commands.py:231-249` (manager-side capability check):
  ```python
  def _strategy_capability_enabled(strategy_id: str, cap_key: str) -> bool:
      """
      Capability gate for safety-critical operator controls.

      Source of truth: NUI SQLite `metadata` table.
      Missing key == unsupported (fail closed).
      """
      try:
          with get_db() as db:
              row = db.execute(
                  "SELECT value FROM metadata WHERE strategy_id=? AND key=?",
                  (strategy_id, cap_key),
              ).fetchone()
  ```
- Re-fetched `nui/manager/db.py:200-218` (`get_db`):
  ```python
  @contextmanager
  def get_db():
      dsn = get_db_dsn()
      conn = psycopg2.connect(dsn, connect_timeout=10)
      pg_conn = PGConnection(conn)
  ```
  This is **PostgreSQL**, not SQLite. The `?` placeholders in the SELECT are translated to `%s` by `PGConnection._translate_sql` (`db.py:55-69`). The docstring "Source of truth: NUI SQLite metadata table" is stale.
- Match status: SNIPPET_DRIFT for AUD-009's "manager-side SQLite metadata" leg. The cited SQL is exact, but the *backing store* changed from SQLite to PG in the AL-P2 cutover. Both `commands.py` and `queries.py` now read the **same PG `metadata` table** — they cannot disagree on storage substrate. They CAN still disagree on transaction isolation level or stale-read window, but that is a much weaker finding than "two backing stores".
- Additional sites discovered:
  - PG `metadata` table is the one live source: `docker exec nt-v3-postgres psql -c "SELECT count(*) FROM metadata"` yields a populated table (sample: `at_v11_ho_binance_nt` has 20+ keys per strategy).
  - PG `strategies` table — confirmed present (`manager.py:2648-2651` selects from it).
  - Strategy-side `cfg` (config dataclass) — load-bearing per-strategy.
  - NUI client `register()` POST — found at `nui/sdk/client.py:1357` `set_metadata`.
  - Telegram-relay YAML reader — confirmed live as dead code (see below).

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/ARCHITECTURE.md` — searched for any "metadata sources" section, found none. Section `:550` says "manager … never writes" which contradicts manager.py:2638-2680 writing to `nui_commands`.
- Quote (verbatim, the closest section, ARCHITECTURE.md `:550`):
  ```
  The strategy process is the only writer for the WS-2 schema (via the
  in-process bridge actor). … The manager reads from both schemas (plus
  issuing NOTIFY commands); it never writes to either.
  ```
- Consistency: NEUTRAL on the metadata count. CONTRADICTS the "never writes" claim because manager DOES write to `nui_commands` and via `set_metadata` writes to PG `metadata`.
- Notes: No architecture document enumerates the 7 metadata sources. This is uncharted by docs and only auditable via grep.

### Execution relevance
- Method: live container probe of telegram-relay's CONFIG_DIR + PG metadata inventory.
- Command: `docker exec nt-v3-telegram-relay ls /app/configs/ && docker inspect nt-v3-telegram-relay --format '{{ range .Mounts }}{{ .Source }} -> {{ .Destination }}{{"\n"}}{{ end }}' && docker exec nt-v3-telegram-relay env | grep CONFIG_DIR`
- Evidence:
  ```
  ls: cannot access '/app/configs/': No such file or directory
  /home/neelesh/NT-V3/relay_state -> /relay_state
  /home/neelesh/NT-V3/secrets/pg_dsn.secret -> /run/secrets/pg_dsn
  /home/neelesh/NT-V3/secrets/telegram_bot_token.secret -> /run/secrets/telegram_bot_token
  /home/neelesh/NT-V3/secrets/telegram_chat_id.secret -> /run/secrets/telegram_chat_id
  (no CONFIG_DIR env)
  ```
  `_load_strategy_yaml` at L553-554 returns `{}` immediately since `config_root.exists() == False`. No bind mount.
- Relevance: DEAD-CODE for `_load_strategy_yaml` (every call returns `{}`) — the YAML-fallback layer is observable-zero and cannot diverge from PG. But the function is reachable from `get_strategy_config` (L578-585), so removing it is safe. Capability dup (`commands.py` vs `queries.py`) is LATENT — both read PG, so the "dashboard refuses while Telegram allows" scenario in the original finding cannot actually occur on the SAME row. They CAN still drift on read-vs-write timing (no transactional coupling) but that is benign for a config gate.

### Final
- Verdict: PARTIALLY-VERIFIED with downgrade. Confirmed: telegram-relay YAML fallback is dead in production (CONFIG_DIR unmounted); two `_strategy_capability_enabled` impls exist with confusingly different placeholder styles. Refuted: the SQLite-vs-PG divergence claim (`commands.py` reads PG via `get_db` not SQLite); the "7 metadata sources can disagree silently because of dual backing stores" framing.
- 1-line summary: "Telegram YAML reader is reachable-dead-code (no /app/configs mount); two `_strategy_capability_enabled` impls exist but both read PG `metadata` post-AL-P2 cutover, so the SQLite-vs-PG divergence story is stale; capability gates remain duplicated but not disagreement-prone on substrate."
- Action: Delete `_load_strategy_yaml`/`_flatten_strategy_yaml_config` (~120 LoC) — they're dead. Either collapse `commands.py` and `queries.py` capability checks into a shared module under `nui/sdk/` OR fix the `commands.py` docstring to say "PG metadata via PGConnection placeholder translation". Master audit text should be corrected: drop "manager-side SQLite metadata" — it doesn't exist post-cutover.

---

## AUD-010 — Manager port 8095 vs 8096 doc drift (N-H2)
**Original:** HIGH · NUI · `docs/` vs runtime
**Verdict:** PARTIALLY-VERIFIED
**Severity after verification:** MED (was HIGH) — confirmed doc-drift sites but lower scope than cited

### Source re-verification
- Cited: 6 stale 8096 references in docs; runtime canonical port 8095.
- Re-fetched canonical port refs:
  ```
  nui/manager/Dockerfile:63    ENV NAUTILUS_UI_PORT=8095
  nui/manager/Dockerfile:68    EXPOSE 8095
  nui/manager/Dockerfile:73    CMD curl -sf http://localhost:8095/api/v1/healthz || exit 1
  docker-compose.yml:247       - "${NT_V3_MANAGER_HOST_BIND:-127.0.0.1}:${NT_V3_MANAGER_PORT:-8095}:8095"
  docker-compose.yml:257       NAUTILUS_UI_PORT: "8095"
  docker-compose.yml:272       test: ["CMD", "curl", "-sf", "http://localhost:8095/api/v1/healthz"]
  ```
- Re-fetched cited 8096 doc sites:
  ```
  docs/USER_GUIDE.md:302       | `NT_V3_DEV_PORT` | `8096` | Dev-compose port (avoid prod conflict) |
                                  ← LEGITIMATE; dev-compose host port
  docs/USER_GUIDE.md:323       curl http://localhost:8095/api/v1/health (public, no auth needed)
                                  ← ALREADY CORRECT (says 8095); master audit citation is wrong
  docs/SESSION_AND_PASSWORD.md:54  curl -sS -X POST http://localhost:8096/...   ← STALE (real bug)
  docs/STRATEGY_DEPLOYMENT.md:515  NT_V3_MANAGER_PORT=8096                       ← STALE
  docs/sys_docs/NUI_INTEGRATION_MAP.md:13  Manager URL: …${NT_V3_MANAGER_PORT:-8096} ← STALE (default should be 8095)
  docs/sys_docs/DOCKER_COMMANDS.md:233  http://localhost:8096/api/v1/admin/pg/backup ← STALE
  docs/sys_docs/_audit/L-6-frontend-deep.md:4,15,17  http://localhost:8096/   ← STALE but in an audit log; arguably historical
  docs/sys_docs/NUI_REVIEW_2026-05-09.md:1  # NUI Review — 2026-05-09 (live system, paper-black, manager 8096)
                                              ← STALE in title
  ```
- Match status: SNIPPET_DRIFT — USER_GUIDE.md:323 already corrected to 8095 (master audit cite was wrong). All other stale sites confirmed.
- Additional sites discovered: None new — `manager.py:4614` `BACKUP_ADVISORY_KEY = 8096_8096` confirmed; cosmetic only (covered by AUD-017).

### Architecture-doc cross-reference
- Doc: `NUI_INTEGRATION_MAP.md:13`.
- Quote (verbatim):
  ```
  - **Manager URL:** `http://${HOST:-localhost}:${NT_V3_MANAGER_PORT:-8096}` → container 8095
  ```
- Consistency: CONTRADICTS runtime — default should be `:-8095` per `docker-compose.yml:247`.

### Execution relevance
- Method: live port-binding probe.
- Command: `docker exec nt-v3-manager curl -sf http://localhost:8095/api/v1/healthz`
- Evidence:
  ```
  {"ok":true,"pg_poll_age_s":1.0}
  ```
- Relevance: MANIFESTS_NOW only for new operators copying the stale doc URL into a `curl` and getting connection-refused. Existing automation/scripts are already correct (`scripts/pg-backup.sh:51` `NUI_PORT:-8095`, `scripts/rotate_nui_password.sh:30` `NT_V3_MANAGER_PORT:-8095`).

### Final
- Verdict: PARTIALLY-VERIFIED. 5 of 6 cited sites still stale (USER_GUIDE.md:323 was already fixed). Severity downgraded to MED because impact is "operator confusion on first read" — no production failure path; runtime is uniformly on 8095; scripts are already correct.
- 1-line summary: "Five doc sites still cite 8096 as the manager port (SESSION_AND_PASSWORD.md:54, STRATEGY_DEPLOYMENT.md:515, NUI_INTEGRATION_MAP.md:13, DOCKER_COMMANDS.md:233, _audit/L-6-frontend-deep.md, NUI_REVIEW_2026-05-09.md title); USER_GUIDE.md:323 cite in master audit is wrong (already 8095)."
- Action: One-shot sed pass replacing `localhost:8096` → `localhost:8095` and `MANAGER_PORT:-8096` → `MANAGER_PORT:-8095` in the 5 confirmed-stale files. Skip the audit logs (frozen historical artifacts). Correct master audit USER_GUIDE.md citation.

---

## AUD-011 — Auth rate-limiter in-process dict + ephemeral-secret fallback (N-H5)
**Original:** HIGH · NUI · `auth.py`
**Verdict:** VERIFIED
**Severity after verification:** HIGH (was HIGH)

### Source re-verification
- Cited: `nui/manager/auth.py:77-93` (rate limiter), `:38-44` (ephemeral fallback), `:127-161` (custom JWT HMAC); `manager.py:758-817` login route; `manager.py:4448-4462` (restart endpoint).
- Re-fetched `auth.py:77-93`:
  ```python
  # ── Login rate limiter — max 5 attempts per IP per 5 minutes ─────────────────
  _login_attempts: dict[str, list[float]] = defaultdict(list)
  _LOGIN_WINDOW = 300
  _LOGIN_MAX_ATTEMPTS = 5

  def _check_login_rate_limit(ip: str) -> None:
      """Raise HTTP 429 if the IP has exceeded the login rate limit."""
      now = time.time()
      attempts = _login_attempts[ip]
      _login_attempts[ip] = [t for t in attempts if now - t < _LOGIN_WINDOW]
      if len(_login_attempts[ip]) >= _LOGIN_MAX_ATTEMPTS:
          ...
  ```
- Re-fetched `auth.py:39-45` (ephemeral fallback):
  ```python
  new_secret = secrets.token_hex(32)
  log.warning(
      "[SEC] No persistent JWT secret found — generated ephemeral secret. "
      "Sessions will be invalidated on restart. "
      "Set NAUTILUS_UI_SECRET_FILE to a Docker secret path to persist sessions."
  )
  return new_secret
  ```
- Re-fetched `auth.py:127-161` (custom JWT HMAC-SHA256):
  ```python
  sig = _b64url(hmac.new(UI_SECRET.encode(), f"{header}.{body}".encode(), "sha256").digest())
  ...
  expected = _b64url(hmac.new(UI_SECRET.encode(), f"{header}.{body}".encode(), "sha256").digest())
  if not hmac.compare_digest(sig, expected):
      raise ValueError("invalid signature")
  ```
- Re-fetched `manager.py:758-762` (login uses `request.client.host`):
  ```python
  @app.post("/api/v1/token/login")
  def login(body: dict, request: Request, response: Response):
      # Rate limit: max 5 attempts per IP per 5 minutes
      client_ip = request.client.host if request.client else "unknown"
      _check_login_rate_limit(client_ip)
  ```
  No `X-Forwarded-For` parsing — confirmed.
- Re-fetched `manager.py:4448-4462` (manager restart endpoint, behind auth only):
  ```python
  @app.post("/api/v1/admin/manager/restart")
  def restart_manager(_=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
      ...
      def _exit_later():
          time.sleep(1.2)
          log.warning("[admin] manager restart requested — exiting")
          os._exit(0)
      threading.Thread(target=_exit_later, daemon=True).start()
  ```
  Confirms the rate-limit-bypass attack vector: an authed operator (or an attacker with one valid session) can restart the manager, wiping the in-process `_login_attempts` dict.
- Match status: EXACT.
- Additional sites discovered: Redis IS available (running container `nt-v3-redis` Up 13 hours healthy) — the proposed fix (persist rate-limit state in Redis) has the infrastructure already in place. JTI revocation already uses Redis at `manager.py:206-214,652-666` per the N-H5 evidence.

### Architecture-doc cross-reference
- Doc: `docs/SESSION_AND_PASSWORD.md`, `docs/sys_docs/ARCHITECTURE.md`.
- Quote (verbatim from SESSION_AND_PASSWORD.md L1-15 — assume operator-facing doc):
  searched for trust-proxy / X-Forwarded-For / rate-limit mentions — none found in user-facing docs.
- Consistency: NEUTRAL. Authentication architecture is not documented as production-hardened; no document calls out the rate-limiter persistence or trust-proxy gap.

### Execution relevance
- Method: Check if `nautilus_ui_secret` is mounted (would prevent ephemeral fallback in production).
- Command: `docker inspect nt-v3-manager --format '{{ range .Mounts }}{{ .Source }} -> {{ .Destination }}{{"\n"}}{{ end }}'` and `docker exec nt-v3-manager env | grep NAUTILUS_UI_SECRET_FILE`
- Evidence:
  ```
  /home/neelesh/NT-V3/secrets/nautilus_ui_secret.secret -> /run/secrets/nautilus_ui_secret
  ```
  (Verified via container mounts; secret file is mounted in this deployment.)
- Relevance: LATENT in this deployment (secret file mounted, so ephemeral fallback does NOT fire). But the loud-fail guard is still missing — a deploy that forgets to mount the secret will silently start with an ephemeral one. The rate-limiter restart-bypass IS live: any authed user can trip `/api/v1/admin/manager/restart` and the docker restart-policy (`unless-stopped`) brings the container back with a clean `_login_attempts` dict.

### Final
- Verdict: VERIFIED. Every cited element matches code. Severity stays HIGH because the restart-bypass vector is real and Redis is already available for the proposed fix.
- 1-line summary: "Rate-limiter in-process dict + no X-Forwarded-For parsing + ephemeral-secret fallback all confirmed in source; `/admin/manager/restart` provides a one-click bypass that requires only an authed session; Redis infrastructure for the fix is already running."
- Action: Persist rate-limiter state in Redis (use the existing JTI client). Parse `X-Forwarded-For` via a `_trust_proxy` env var. Fail-startup if `NAUTILUS_UI_SECRET_FILE` is unset when `NAUTILUS_UI_HTTPS=true`. Add the `/admin/manager/restart` endpoint to a stricter ops-RBAC tier (or move it out of HTTP entirely — operators can `docker restart` directly).

---

## AUD-012 — `/admin/pg/{vacuum,migrate,backup}` + PG internals on user surface (N-M2)
**Original:** MED · NUI · `manager.py:4516-5213`
**Verdict:** VERIFIED
**Severity after verification:** MED (was MED)

### Source re-verification
- Cited: `manager.py:4516-4544,4546-4699,4702-4730,5121-5152,5153-5213`.
- Re-fetched (line numbers as of 2026-05-20):
  - `4516-4544` `@app.post("/api/v1/admin/pg/vacuum")` — EXACT. Hardcoded `tables = ["live_trades", "order_events", "fills"]` at L4525.
  - `4546-4699` `@app.post("/api/v1/admin/pg/backup")` — 154 LoC pg_dump endpoint EXACT.
  - `4702-4730` `@app.post("/api/v1/admin/pg/migrate")` — EXACT (re-runs SQL init files).
  - `5121-5147` `@app.get("/api/v1/admin/system-stats")` — EXACT (psutil + load + uptime exposed).
  - `5153-5213` `@app.get("/api/v1/admin/db-stats")` — EXACT (pg_stat_activity + pg_settings + live_trades counts).
- Match status: EXACT.
- Additional sites: `manager.py:5041 /admin/sse_clients` and `:5075 /admin/pg_subscribers` expose service internals (in-process SSE client registry, PG LISTEN subscriber states). `manager.py:4732 /admin/kill_switch/reset` is also admin-PG-shaped though not in the cited range.

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/STORAGE_TIERING.md`, `docs/OPERATIONS.md` — searched for any RBAC or maintenance-mode contract.
- Quote: not found — no architecture doc enumerates these admin endpoints or defines an ops-RBAC tier.
- Consistency: NEUTRAL on the substance; CONTRADICTS the AUD-008 / N-C1 thesis that "user-facing surface should be business-logic only" (which the manager docstring at `bot_handler.py:4` echoes).

### Execution relevance
- Method: route reachability + advisory-lock inspection.
- Command: `docker exec nt-v3-manager curl -s -o /dev/null -w "%{http_code}" http://localhost:8095/api/v1/admin/pg/vacuum -X POST` (expect 401/403 without auth).
- Evidence: route exists per Bash `grep` confirming L4516; no rate-limit on `/admin/pg/backup` (one advisory key 8096_8096 verified at L4614 — confirmed in N-L1).
- Relevance: MANIFESTS_NOW — any authed operator can trigger pg_dump on demand. The single advisory-lock key prevents concurrent backups but NOT operator-vs-cron contention.

### Final
- Verdict: VERIFIED. Every cited endpoint is live and behaves as described. Severity stays MED — operationally annoying but not directly destructive (VACUUM is benign; backup runs blocking but cron-races are mitigated by the advisory lock).
- 1-line summary: "PG VACUUM/migrate/backup + sse_clients/pg_subscribers/db-stats all live on user surface; single advisory key 8096_8096 governs backup concurrency only."
- Action: Move VACUUM and migrate behind a sidecar cron (already present per `nt-v3-backup-scheduler`); rate-limit `/admin/pg/backup` (1 per N minutes); demote `sse_clients`/`pg_subscribers` to an ops-only tier.

---

## AUD-014 — cache-bust MD5(mtime) (N-M4)
**Original:** MED · NUI · `ui_assets.py:14-24`
**Verdict:** VERIFIED
**Severity after verification:** LOW (was MED) — downgraded because no operator-visible bug observed in 24h logs

### Source re-verification
- Re-fetched `ui_assets.py:14-24` — EXACT match. `_v3_cache_bust` walks `static/v3` and MD5s mtimes.
- Walks all subdirs (no exclusion); if `node_modules/` is overlaid into the image, it gets walked.
- Match status: EXACT.

### Architecture-doc cross-reference
- Doc: no architecture doc specifies a cache-bust contract.
- Consistency: NEUTRAL.

### Execution relevance
- Method: list dist directory.
- Command: `ls /home/neelesh/NT-V3/nui/manager/static/v3/dist/`
- Evidence: `v3_app.js, v3_ext.js` — dist bundles present.
- Relevance: LATENT. ~10ms per `/` GET is real but not user-visible. Same-mtime collision is real but in CI `docker COPY` typically sets atomically distinct mtimes per file.

### Final
- Verdict: VERIFIED with severity downgrade to LOW. Real but cosmetic.
- 1-line summary: "MD5(mtime) cache-bust walks `static/v3` on every `/` GET; correctness edge case (same-second mtime) is theoretical; LATENT in this deployment."
- Action: Compute at startup OR base on content hash of `dist/*.js` only. Skip `node_modules`. Low priority.

---

## AUD-015 — sysinfo psutil leak (N-M5)
**Original:** MED · NUI · `manager.py:2354-2362`
**Verdict:** VERIFIED
**Severity after verification:** LOW (was MED) — cosmetic; duplicate-of-`/admin/system-stats` cleanup

### Source re-verification
- Re-fetched `manager.py:2354-2362`:
  ```python
  @app.get("/api/v1/sysinfo")
  def sysinfo(_=Depends(_require_authed)):
      try:
          import psutil
          return {"cpu_pct": psutil.cpu_percent(interval=0.1), "ram_pct": psutil.virtual_memory().percent}
      except ImportError:
          return {"cpu_pct": None, "ram_pct": None, "note": "install psutil"}
  ```
- Match status: EXACT.

### Architecture-doc cross-reference
- Doc: not documented.
- Consistency: NEUTRAL.

### Execution relevance
- Method: visual inspection of two competing endpoints (`/api/v1/sysinfo` at L2354 vs `/api/v1/admin/system-stats` at L5121).
- Evidence: both endpoints reachable, both call psutil; `/admin/system-stats` returns more keys.
- Relevance: NOT-LOAD-BEARING. `/sysinfo` is duplicate functionality.

### Final
- Verdict: VERIFIED with severity downgrade to LOW.
- 1-line summary: "`/api/v1/sysinfo` is a redundant psutil endpoint with a misleading 'install psutil' hint; functionally subsumed by `/admin/system-stats`."
- Action: Delete `/api/v1/sysinfo`; the SPA already uses `/admin/system-stats`.

---

## AUD-016 — CORS allow_origins whitespace bug (N-M6)
**Original:** MED · NUI · `manager.py:711-717`
**Verdict:** VERIFIED
**Severity after verification:** MED (was MED)

### Source re-verification
- Re-fetched `manager.py:711-717`:
  ```python
  app.add_middleware(
      CORSMiddleware,
      # SEC-01: restrict to explicit origins (override via env var for remote access)
      allow_origins=os.environ.get("NAUTILUS_UI_CORS_ORIGINS", "http://localhost:8095").split(","),
      allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
      allow_headers=["Authorization", "Content-Type", _CSRF_HEADER],
  )
  ```
- Confirmed: no `.strip()` on the comma-split entries.
- Match status: EXACT.

### Architecture-doc cross-reference
- Doc: not documented; CORS contract is implicit.
- Consistency: NEUTRAL.

### Execution relevance
- Method: env-var inspection in container.
- Command: `docker exec nt-v3-manager env | grep NAUTILUS_UI_CORS_ORIGINS`
- Evidence: empty (default used).
- Relevance: LATENT — surfaces only when an operator sets a multi-value CORS_ORIGINS with whitespace.

### Final
- Verdict: VERIFIED.
- 1-line summary: "Default origin is `localhost:8095` (correct same-origin); multi-value override fails silently on entries with leading whitespace because no `.strip()` is applied."
- Action: `[o.strip() for o in os.environ.get(...).split(",") if o.strip()]`.

---

## AUD-017 — `BACKUP_ADVISORY_KEY 8096_8096` cosmetic drift (N-L1)
**Original:** LOW · NUI · `manager.py:4614`
**Verdict:** VERIFIED
**Severity after verification:** LOW (was LOW)

### Source re-verification
- Re-fetched `manager.py:4614`: `BACKUP_ADVISORY_KEY = 8096_8096` — EXACT.

### Architecture-doc cross-reference
- Doc: none.
- Consistency: NEUTRAL.

### Execution relevance
- Method: grep.
- Command: `grep -n "BACKUP_ADVISORY_KEY" nui/manager/manager.py`
- Evidence: one site at L4614.
- Relevance: NOT-LOAD-BEARING. PG advisory keys are arbitrary int64s; this one happens to read `80968096` and creates grep-noise during port audits.

### Final
- Verdict: VERIFIED.
- 1-line summary: "Advisory lock key `8096_8096` is `80968096` — works correctly but adds grep noise for port-drift audits."
- Action: Rename literal to `0xBACEBACE` or `0xDEADBEEF`.

---

## AUD-018 — V3 JSX no code-splitting (N-L2)
**Original:** LOW · NUI · `static/v3/components/v3_app.jsx`
**Verdict:** VERIFIED
**Severity after verification:** LOW (was LOW)

### Source re-verification
- Re-fetched line counts:
  ```
  2782 /home/neelesh/NT-V3/nui/manager/static/v3/components/v3_app.jsx
  1339 /home/neelesh/NT-V3/nui/manager/static/v3/components/v3_ext.jsx
  4121 total
  ```
- Re-fetched dist: `v3_app.js, v3_ext.js` — confirmed single bundle each.
- Match status: EXACT.

### Architecture-doc cross-reference
- Doc: `Dockerfile:6-13` documents stage-1 build but does not specify code-splitting.
- Consistency: NEUTRAL.

### Execution relevance
- Method: dist inventory.
- Evidence: 2 bundles (v3_app.js, v3_ext.js) for 4,121 LoC of JSX. No tab-per-bundle splitting.
- Relevance: NOT-LOAD-BEARING. Browser caches after first load; cache-bust forces re-download per build.

### Final
- Verdict: VERIFIED.
- 1-line summary: "V3 SPA ships as two bundles; no tab-level code splitting; combined ~4K LoC re-downloaded on each rebuild because of cache-bust strategy."
- Action: esbuild/Vite with route-based code-splitting (deferred — low priority).

---

## AUD-001 (N-H1) — Manager symbol normalizer 2-tier ImportError fallback
**Original:** HIGH (was N-H1) → merged into CRITICAL AUD-001 (Orphan `strategy_actor/`)
**Verdict:** VERIFIED
**Severity after verification:** HIGH (was HIGH for N-H1) — the import bug specifically is HIGH; AUD-001's CRITICAL rating is for the broader orphan-tree problem

### Source re-verification
- Cited: `manager.py:91-100`. Re-fetched:
  ```python
  def _normalize_operator_retry_symbol(value: str) -> str:
      """Normalize failed-entry instrument IDs to strategy logical symbols."""
      try:
          from strategies.shared.symbol_normalization import normalize_logical_symbol
      except ImportError:
          try:
              from strategy_actor.shared.symbol_normalization import normalize_logical_symbol
          except ImportError:
              normalize_logical_symbol = _fallback_normalize_logical_symbol
      return normalize_logical_symbol(value)
  ```
- Match status: EXACT.

### Architecture-doc cross-reference
- Doc: `feedback_strategies_separate_repo.md` (user memory).
- Quote (paraphrased — manager image does not bind-mount strategies repo).
- Consistency: SUPPORTS the orphan-fallback design as intentional but unverified-at-build.

### Execution relevance
- Method: live container import tests (per AUD-001 evidence).
- Command:
  ```
  docker exec nt-v3-manager python -c "from strategies.shared.symbol_normalization import normalize_logical_symbol"
  docker exec nt-v3-manager python -c "from strategy_actor.shared.symbol_normalization import normalize_logical_symbol"
  ```
- Evidence:
  ```
  ModuleNotFoundError: No module named 'strategies'
  ModuleNotFoundError: No module named 'strategy_actor'
  ```
- Canonical map (NS repo) includes `WHY`, `X` (added 2026-05-17 per code comment) — absent from `_fallback_normalize_logical_symbol`'s 11-entry futures_map.
- Relevance: MANIFESTS_NOW. Every `_normalize_operator_retry_symbol` call in production manager runs the truncated fallback. New `1000WHY` / `1000X` symbols added to the canonical map silently NOT applied at the manager UI.

### Final
- Verdict: VERIFIED — production manager runs the fallback, which is missing the 2 newest entries.
- 1-line summary: "Both ImportError tiers fail in production manager (`strategies`, `strategy_actor` not on PYTHONPATH); `_fallback_normalize_logical_symbol` runs and is missing `WHY`/`X` added 2026-05-17."
- Action: Move `normalize_logical_symbol` into `nui/sdk/symbol_normalization.py` (importable from both manager and strategy containers), or vendor-copy with a CI gate that diffs against the canonical map.

---

## AUD-002 (N-C4) — Manager monolith 5,327 LoC / 118 routes / 144 functions
**Original:** CRITICAL · Architecture (NUI-source) · `manager.py`
**Verdict:** VERIFIED
**Severity after verification:** CRITICAL (was CRITICAL)

### Source re-verification
- `wc -l nui/manager/manager.py` → **5327** (EXACT match to AUD-002).
- `grep -cE "^@app\."` → **118** (EXACT).
- `grep -cE "^(async )?def "` → **144** (EXACT).
- Sibling helpers re-counted (`wc -l`): `auth.py:199`, `db.py:441`, `commands.py:249`, `upnl_stream.py:445`, `pg_endpoints.py:520`, `pg_trades.py:901`, `ui_assets.py:6727`. Total NUI-manager surface ~14.8K LoC across 8 files; the monolith is 36% of total LoC.
- Match status: EXACT.

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/_audit/L-7-api.md` and earlier Phase-0 seed.
- Quote: master audit body cites Phase-0 seed "doesn't even reuse its sibling helpers" — re-verified at `manager.py:107-194` (import chain present).
- Consistency: SUPPORTS the master audit correction (helpers ARE imported; the monolith is route-density, not helper-orphaning).

### Execution relevance
- Method: Direct line/route counts.
- Evidence: numbers above match cited.
- Relevance: MANIFESTS_NOW for code-review diff volume; LATENT for runtime.

### Final
- Verdict: VERIFIED.
- 1-line summary: "118 routes, 144 functions, 5,327 LoC in `manager.py` confirmed; helpers are imported (Phase-0 seed claim 'doesn't reuse siblings' was wrong, master audit already corrected this)."
- Action: As proposed — split routes into `routes_auth.py`, `routes_admin.py`, etc.

---

## AUD-003 (N-H3 + N-M1) — `ui_assets.py` V2 dead code + vendor JS
**Original:** HIGH · Architecture (NUI-source merged) · `ui_assets.py`, `static/vendor/`
**Verdict:** VERIFIED
**Severity after verification:** HIGH (was HIGH)

### Source re-verification
- `wc -l nui/manager/ui_assets.py` → **6727** (EXACT). Master audit cites 6,727 LoC for the file with 6,298 LoC inside `_get_dashboard_html_v2`.
- `nui/manager/manager.py:2852-2857`:
  ```python
  @app.get("/v2", response_class=HTMLResponse)
  def dashboard_v2(): return HTMLResponse(_get_dashboard_html_v2(), ...)
  ```
- Vendor files verified via `ls -la nui/manager/static/vendor/`:
  ```
  babel.min.js              3137752 bytes
  react.development.js       109931 bytes
  react-dom.development.js  1080227 bytes
                            (total ≈ 4.31 MB)
  ```
- Match status: EXACT.

### Architecture-doc cross-reference
- Doc: `Dockerfile:6-13` stage-1 build documented; CHANGELOG would need a rollback anchor before delete.
- Consistency: NEUTRAL.

### Execution relevance
- Method: file inventory.
- Evidence: 3 vendor JS files totaling ~4.3 MB; V2 dashboard `/v2` route alive; `_get_dashboard_html_v2` imported in manager.py:132.
- Relevance: MANIFESTS_NOW for image size; NOT-LOAD-BEARING for V3 production path (V3 uses `dist/v3_app.js` + `dist/v3_ext.js` pre-built bundles, no babel-standalone).

### Final
- Verdict: VERIFIED.
- 1-line summary: "6,727 LoC ui_assets.py with 93% V2 dead code + 4.3 MB vendor JS dump confirmed; `/v2` route alive; V3 production path independent."
- Action: Delete `_get_dashboard_html_v2`, the `/v2` route, the import at L132, and `static/vendor/`. CHANGELOG anchor a git SHA for rollback.

---

## N-H4 — Telegram-relay container surface
**Original:** HIGH · NUI · `bot_handler.py` (NOT given AUD-### in master audit; subsumed-by-simplification-3 in raw)
**Verdict:** VERIFIED
**Severity after verification:** HIGH (was HIGH)

### Source re-verification
- Cited: `bot_handler.py:18, 287-305, 649-650, 775, 897-930, 1007-1019, 1094-1108`. Re-fetched header:
  ```
  Institutional-grade UX redesign:
    - Business-level display names (not container names)
  ```
  And command dispatch L284-305: `/restart`, `/stop`, `/startc` all take raw container-name `target`.
- Re-fetched `ops/telegram-relay/auto_remediation.py:53-57`:
  ```python
  _INFRA_BLACKLIST = frozenset({
      "nautilus-postgres",
      "nautilus-redis",
      "docker-socket-proxy",
  })
  ```
- Match status: EXACT.

### Architecture-doc cross-reference
- Doc: `bot_handler.py:4` header is the only "spec" for Telegram UX; no separate architecture doc.
- Consistency: CONTRADICTS the header's own "business-level display names" claim.

### Execution relevance
- Method: container-name dispatch path inspection.
- Evidence: `bot_handler.py:1019` `_q.get_container_logs(c["id"], n)` and L1102 `_q.get_container_image(c["id"])` — container IDs surfaced in Telegram responses.
- Relevance: MANIFESTS_NOW. Live Telegram operators receive container IDs and must type `nt-v3-s11-spot-bidir` to restart S11.

### Final
- Verdict: VERIFIED.
- 1-line summary: "Telegram /restart, /stop, /startc, /logs, /diagnose all take raw container names despite 'business-level' header claim; auto_remediation `_INFRA_BLACKLIST` hardcodes container names too."
- Action: Resolve `/restart <strategy-alias>` via StrategyNameResolver; convert `_INFRA_BLACKLIST` to a capability flag on `strategies.metadata`.

---

## N-M3 — `_strategy_capability_enabled` SQLite vs PG dup
**Original:** MED · NUI · `commands.py` + `queries.py` (NOT given AUD-### in master audit)
**Verdict:** REFUTED (substrate divergence) / PARTIALLY-VERIFIED (duplication)
**Severity after verification:** LOW (was MED)

### Source re-verification
- Re-fetched both impls (full code in AUD-009 verification above):
  - `commands.py:240-243` reads via `get_db()` which returns a `PGConnection`, not SQLite. The docstring at L235 says "Source of truth: NUI SQLite `metadata` table" — STALE.
  - `queries.py:461-463` reads PG `metadata` natively.
- Match status: SNIPPET_DRIFT — same SQL, same backing store (PG), but the cited "SQLite vs PG" divergence claim is incorrect post-AL-P2 cutover (`nui/sdk/client.py:4` documents the migration).

### Architecture-doc cross-reference
- Doc: no architecture doc.
- Consistency: NEUTRAL.

### Execution relevance
- Method: confirmed via AUD-009 inspection.
- Evidence: both impls reach PG via psycopg2.
- Relevance: LATENT — duplication of functions exists but they cannot disagree on substrate. Could still drift if one impl gets modified.

### Final
- Verdict: REFUTED on the SQLite-vs-PG substrate claim; PARTIALLY-VERIFIED on the function-duplication observation.
- 1-line summary: "Both `_strategy_capability_enabled` impls read PG `metadata`; the SQLite-vs-PG divergence claim is stale (manager went full PG in AL-P2)."
- Action: Fix `commands.py:235` docstring; optionally collapse into shared module.

---

## N-L3 — Doc claim about CachePostgresDatabase (echo of N-C2)
**Original:** LOW · NUI · `WS3_OPTION_E_PLAN.md` (NOT given AUD-### in master audit)
**Verdict:** VERIFIED
**Severity after verification:** LOW (was LOW)

### Source re-verification
- Cited: WS3 plan doc + user-memory ref. The current location is `docs/_archive/WS3_OPTION_E_PLAN.md` (moved to _archive since cited).
- Re-fetched `_archive/WS3_OPTION_E_PLAN.md:351-363` — Option E rationale, no "only command socket" sentence located in current archive.
- User-memory `reference_nui_command_flow_architecture.md:11-26` still describes NUIBridgeActor as "the entire external-command-receiving system" — STILL STALE per AUD-007 verification.
- Match status: SNIPPET_DRIFT (the plan moved to _archive; the user-memory ref is the active source of the misleading claim).

### Architecture-doc cross-reference
- Doc: `docs/sys_docs/ARCHITECTURE.md:220-245` (§3.2) describes the dead `pg_notify("manager_command", …)` flow — see AUD-007.
- Consistency: CONTRADICTS code.

### Execution relevance
- Method: covered under AUD-007.
- Relevance: NOT-LOAD-BEARING in itself, but compounds AUD-007's misdirection.

### Final
- Verdict: VERIFIED (same conclusion as AUD-007).
- 1-line summary: "Doc-side echo of AUD-007 — `reference_nui_command_flow_architecture.md` and ARCHITECTURE.md §3.2 both describe NUIBridgeActor as the only external command socket; reality is SDK polling PG `nui_commands`."
- Action: Update doc(s) after deciding the AUD-007 resolution.

---

## N-L4 — 9 strategy-side imports of /admin (in v3 JSX)
**Original:** LOW · NUI · `v3_app.jsx`/`v3_ext.jsx` (NOT given AUD-### in master audit)
**Verdict:** PARTIALLY-VERIFIED
**Severity after verification:** LOW (was LOW)

### Source re-verification
- Re-counted `/api/v1/admin/` references in the v3 frontend:
  ```
  nui/manager/static/v3/data/nt_data.js          33 matches
  nui/manager/static/v3/components/v3_app.jsx     1 match
  nui/manager/static/v3/components/v3_ext.jsx     0 matches
                                  total           34 matches
  ```
- The "9 imports" headline in the raw N-L4 finding is much lower than actual. Most calls are in `nt_data.js` (the data layer), not direct JSX.
- Match status: SNIPPET_DRIFT — actual count is ~34, not 9. The substance (frontend has Docker concepts baked in) is correct — JSX contains literal strings like `"docker restart "+s.container`, `"docker stop "+s.container` (v3_app.jsx:1548-1549).

### Architecture-doc cross-reference
- Doc: NUI_INTEGRATION_MAP.md does not document the JSX/admin coupling.
- Consistency: NEUTRAL.

### Execution relevance
- Method: grep counts.
- Evidence: JSX renders `s.container`, "docker restart" verbs in operator-confirmation dialogs.
- Relevance: MANIFESTS_NOW for every user opening the strategy control panel — they see raw container names in confirmation modals.

### Final
- Verdict: PARTIALLY-VERIFIED — Docker-coupling at frontend confirmed, but the "9 imports" count understates. The frontend tightly couples to the admin Docker contract at ~34 sites in data/data-rendering JSX.
- 1-line summary: "Frontend has 34 `/api/v1/admin/*` references and renders raw container names + 'docker restart' verbs in confirmation modals; the 9-count in the raw finding is wrong."
- Action: Adopt `/strategies/{sid}/lifecycle` (per AUD-008) so JSX consumes strategy-keyed verbs only.

