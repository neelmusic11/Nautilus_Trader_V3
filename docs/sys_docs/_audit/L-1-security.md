# L-1 Security — adversarial audit of NT-V3 NUI

**Reviewer:** Security (1 of 8)
**Repo state:** /home/neelesh/NT-V3 @ branch master, files as of 2026-05-09
**Scope:** auth, cookies, CSRF, SQLi, XSS, container privilege, audit-trail integrity, path/command injection, rate-limit/DoS, live-trading-specific risks. Tests **NOT** executed; static review only.

---

## 1. Executive summary

NT-V3 NUI is **conditionally safe** to run live trading: the platform's hard guardrails (HttpOnly cookies, SameSite=strict, double-submit CSRF on every state-changing route I checked, parameterised SQL throughout, React auto-escaping, manager runs as UID 1000 with `read_only:true` + `cap_drop: ALL`, secrets exclusively via Docker secret files, manager confined to a `127.0.0.1`-bound port by default, `docker-socket-proxy` blocks `EXEC`) are well executed and would survive a hostile browser extension, a CSRF attempt, and most dump-and-replay attacks. **No critical-severity exploitable bug was found in the request path.**

**Top three risks before next live trade:**

1. **Audit trail is tamperable by the manager's own role** — `nt_trading_ops` is the DB owner so the SQL `REVOKE UPDATE,DELETE ON nui_audit_log FROM strategy_user` (`postgres/init/27_manager_tables.sql:148`) does not bind it; the reaper actively *does* `UPDATE nui_audit_log` (`commands.py:160,178`). A manager-process compromise (or a malicious operator with shell on the PG container) can rewrite history. There is no second copy outside Postgres.
2. **No JWT revocation list. A leaked access token works until `exp`.** Refresh-cookie rotation (PR `570fd48`) supersedes the old refresh JWT but does not blacklist it — and the same applies to access tokens. Sole revocation lever today is rotating `NAUTILUS_UI_SECRET` (forces global re-login). A 30-day refresh TTL × no revocation = a leaked refresh JWT is a 30-day key.
3. **Single-password operator model with audit `actor` hard-coded to `web_ui`** — *every* dashboard action is logged as the same actor. Two operators sharing the credential are forensically indistinguishable. Combined with risk #1 and the fact that `kill_switch/reset` and `force_exit all` have no second-factor or typed-confirmation, one mis-clicked button is unattributable post-fact.

The remaining findings are mostly Important rather than Critical — see §3.

---

## 2. Critical findings (block next live trade)

> *I could not find an exploit chain that an external attacker can land cold. Every state-changing route is auth + CSRF gated, SQL is parameterised, React escapes, and the manager has good cap/network hygiene. Two findings rise to "Critical for live trading" because of operational blast-radius, not because of a remote-exploit primitive.*

### C-1. Audit trail is mutable by the manager process — no append-only enforcement against the DB-owner role
**File:** `postgres/init/02_permissions.sql:31`, `postgres/init/27_manager_tables.sql:148`, `nui/manager/commands.py:160`, `nui/manager/commands.py:178`
**Scenario:** the manager runs as PG role `nt_trading_ops`. That role is created by `docker-compose.yml:161` (`POSTGRES_USER: nt_trading_ops`) — so it is the *database owner*. PG's `REVOKE UPDATE,DELETE` against an owner is a no-op (owners can re-`GRANT`, and bypass via DEFAULT PRIVILEGES). The reaper relies on this — `commands.py:160` and `:178` actively `UPDATE nui_audit_log SET result=...` with no error. Attacker model: an operator (or anyone who steals the manager's PG password from `secrets/pg_dsn.secret`, or anyone with shell on the manager container) can `UPDATE nui_audit_log SET action='no_op'` or `DELETE` rows for the window they want to erase. Telegram-relay only NOTIFY-fires on INSERT (`postgres/init/29_nui_audit_log_notify.sql:48`), so a post-hoc tamper is invisible.
**Why it works:** the REVOKE in 02_permissions.sql applies to `strategy_user`, never to the owner. There is no secondary store (e.g. an external WORM log, a file-backed copy, or a pg_audit extension) that would catch a tamper after the fact.
**Mitigation:**
  - Ship `nui_audit_log` writes through a SECURITY DEFINER function owned by a separate role, with that role granted INSERT only and the underlying table locked behind `REVOKE ALL ... FROM PUBLIC` + only the SECURITY DEFINER fn allowed.
  - Replace the reaper's UPDATE-of-audit-rows with INSERT-of-correction-row (append-only model: corrections layer on top, originals never touched). Apps like double-entry bookkeeping handle this with a "corrected_by" link column.
  - Stream audit rows out via Telegram (already partially wired) **and** to a second stamping service (e.g. logrotated structured-log file inside the manager container's `/tmp` that gets shipped off-host every few minutes).
  - At minimum, before next live trade, document this as an accepted risk and add a daily comparison job that compares last-N hours of audit rows against the corresponding tail of a manager-side write-only file.

### C-2. No JWT revocation; refresh-cookie rotation merely supersedes
**File:** `nui/manager/auth.py:127-158`, `nui/manager/manager.py:658-709`
**Scenario:** A access-token leaks (memory dump, browser-extension exfiltration, log capture before `verify_token` masks). The token validates against `verify_token` with sole gates `sig`, `type`, `exp`. There is no `jti`, no `iat` lower-bound, no per-user-version-counter, no denylist. So a stolen token works until `exp` (default 15 min, configurable to 24 h via `NAUTILUS_UI_ACCESS_TTL_S`).
   For refresh tokens, `manager.py:700` does `set_cookie(... new_refresh)` but the OLD refresh JWT is **not** added to a denylist — it is still individually valid until its own `exp` (default 30 d, tunable up to 365 d). The PR comment on `manager.py:695-699` says "if a refresh JWT leaked, the attacker had a 30-day window" — what the rotation actually buys is "the SPA's NEXT refresh attempt with the old cookie will fail" (because the SPA's cookie jar replaces it), but an attacker who saved a copy of the old cookie can replay until `exp`.
**Why it works:** stateless JWT + no server-side track of issued/revoked.
**Mitigation:**
  - Implement a `jti` column. On `/token/refresh`, mark the old refresh's `jti` as revoked. `verify_token` checks denylist.
  - For access tokens, accept that 15-min TTL is the revocation surface and keep TTL tight. A typical safe default for live-trading-control tokens is 5 min access + cookie path-scoping per-route family.
  - Document `NAUTILUS_UI_SECRET` rotation as the panic-button (already in `scripts/rotate_nui_password.sh:14-21`) — that's not a substitute for jti revocation but it's the existing escape hatch.

---

## 3. Important findings (next session)

### I-1. `/api/v1/admin/nui_metadata/{key}` accepts ANY key, not just the UI's editable allow-list
**File:** `nui/manager/manager.py:4537-4555` vs `:4522-4524`
**Scenario:** the GET endpoint exposes a `editable_keys = {kill_switch, market_direction, maintenance_mode, telegram_enabled, portfolio_stats_interval_s, regime_classify_interval_h}` set. The SET endpoint does **not** enforce this; an authenticated client can `POST /api/v1/admin/nui_metadata/<arbitrary>` with any value and overwrite anything in `metadata` keyed against `__system__` — for example, `schema_version`, an internal capability flag, or the system kill-switch state without going through `/admin/kill_switch/reset`. A malicious browser extension that has scraped the CSRF cookie can flip kill switches behind the operator's back.
**Mitigation:** server-side allow-list check identical to `editable_keys` in the SET handler. Also explicitly reject keys with PG-special characters or > N bytes.

### I-2. `/api/v1/debug/msgbus` is auth-bypassed when `NAUTILUS_DEBUG=1`
**File:** `nui/manager/manager.py:744-785`
**Scenario:** the gate is `if not os.environ.get("NAUTILUS_DEBUG"): raise 404`. There is no `Depends(require_auth)`. If an operator ever sets `NAUTILUS_DEBUG=1` in production (e.g. troubleshooting), the endpoint becomes anonymous and queries PG (`SELECT FROM events WHERE event_type='MSGBUS_DIAGNOSTIC'`). Worse, since manager binds 127.0.0.1 by default, this also assumes the attacker is on-host — but if `NT_V3_MANAGER_HOST_BIND=0.0.0.0` is ever set behind a reverse proxy, this becomes externally reachable.
**Mitigation:** add `_=Depends(require_auth)`. Debug should require auth + env flag, not env flag alone.

### I-3. Kill-switch reset has no typed confirmation / dual-control
**File:** `nui/manager/manager.py:4325-4339`
**Scenario:** A logged-in operator (or anyone with the CSRF cookie + browser session) can `POST /api/v1/admin/kill_switch/reset` and immediately re-enable trading on every strategy. There's no second-factor, no typed "RESUME" string check, no co-operator approval. For a live-trading kill-switch, this is the single most consequential button on the dashboard.
**Mitigation:** require the body to contain `confirm: "RESUME-{epoch_minute}"` or similar typed-confirmation. The pattern is already in place for `/orphans/purge` (`manager.py:4886` requires `confirm: true`) — extend it.

### I-4. Force-exit `tradeid="all"` is a single-click action with no second-factor
**File:** `nui/manager/manager.py:1238-1299`
**Scenario:** `POST /api/v1/strategies/{sid}/forceexit` body `{"tradeid": "all"}` queues `CLOSE_ALL` for the strategy. The audit row is written before the command runs (good), but there is no double-confirm. A compromised operator browser (XSS on a different domain whose cookies somehow leak — n/a here because SameSite=strict, but a malicious browser extension has access to the page) can fire CLOSE_ALL.
**Mitigation:** require body `confirm: true` plus operator-typed strategy-id echo for `tradeid="all"`. Same on the V3 UI's "Close All" button so the action is consistent end-to-end.

### I-5. `nt_trading_ops` operator-DB role used as both manager principal AND audit-write principal
**File:** `docker-compose.yml:160-162`, all SQL in `postgres/init/`
**Scenario:** related to C-1; even without considering tampering, separating `manager_writer` (INSERT-only on audit, SELECT/INSERT/UPDATE on commands and metadata) from a `manager_admin` role would reduce blast radius if a SQLi were ever found in *one* code path.
**Mitigation:** introduce a least-privilege role for the audit/commands write path; give `nt_trading_ops` only what it strictly needs.

### I-6. No rate-limit on `/api/v1/token/refresh`
**File:** `nui/manager/manager.py:658-709`, `nui/manager/auth.py:82-93`
**Scenario:** `_check_login_rate_limit` is called only on `/token/login`. `/token/refresh` accepts a refresh JWT and mints a fresh access cookie. With a leaked or guessed refresh, an attacker can hammer the endpoint. Guessing a 256-bit HMAC signature is not feasible, but in scenarios where the refresh cookie is *partially* known (e.g. a side-channel revealed truncated values) a rate-limit is the second layer of defence. Also: any abusive client (legitimate buggy SPA, malicious actor) hitting `/token/refresh` 1000s of times consumes manager + PG threads with no governor.
**Mitigation:** apply the same `_check_login_rate_limit` window to `/token/refresh` (looser cap, e.g. 30/IP/min — refreshes are legitimate roughly every 13 min).

### I-7. SSE subscriber list is unbounded
**File:** `nui/manager/manager.py:218-289`
**Scenario:** an authenticated client can open many concurrent SSE connections (`/api/v1/events`). Each appends to `_sse_queues` (`manager.py:262`); per-queue is bounded at 200 messages, but the LIST itself has no cap. An attacker (or a buggy client) opening 1000s of EventSources fans every broadcast across all of them — both wedge memory and starve other subscribers. Combined with the broadcast loop in `_put` taking `_sse_lock` over the full list, throughput degrades quadratically.
**Mitigation:** cap `_sse_queues` length (e.g. 64). On overflow either reject (HTTP 429) or evict the oldest queue. Also consider a per-IP cap.

### I-8. Login rate-limit is keyed on `request.client.host` with no proxy-header support
**File:** `nui/manager/auth.py:82-93`, `nui/manager/manager.py:600`
**Scenario:** if the manager is ever deployed behind a reverse proxy (the `NAUTILUS_UI_CORS_ORIGINS` envelope hints this is supported), every real client IP collapses to the proxy's source IP. Result: 5 attempts globally, not per-real-IP. Two effects: (a) credential-stuffing attacker only burns 5 attempts of headroom in the global counter to deny everyone else, (b) one mis-typed password from a single operator behind the same NAT locks every operator out for 5 min.
**Mitigation:** read `X-Forwarded-For` rightmost trusted hop when behind a proxy (gated by `NAUTILUS_UI_TRUST_PROXY` env). Don't trust the header by default.

### I-9. `_login_attempts` dict is unbounded across attacker IPs
**File:** `nui/manager/auth.py:78`
**Scenario:** distinct IPs each get a new `_login_attempts[ip]` list. The dict is never pruned for IPs that fall out of the window. An attacker that sources from a botnet of M IPs grows the dict to M entries — small per-entry, but DoS pressure on a long-running process. Memory growth is real but slow; not exploitable as a hard kill.
**Mitigation:** periodic GC of the dict in the heartbeat thread — drop entries whose lists have been empty after windowing.

### I-10. `pg-backup.sh` puts the NUI password into curl argv
**File:** `scripts/pg-backup.sh:62-66`
**Scenario:** line 65 runs `curl ... -d "{\"password\":\"$PASSWORD\"}" ...`. The `--data` value goes into curl's argv on the host — visible to anyone who runs `ps aux` on the host (or in `/proc/<pid>/cmdline`) for the lifetime of that curl. The script runs inside the `backup-scheduler` container, so the exposure is to other processes inside that container — which is run as UID 1000 with `cap_drop: ALL` and `read_only: true`, so the blast radius is small. But still: the password is visible to any process namespace inside `nt-v3-backup-scheduler` for the duration of the curl.
**Why it works:** curl exposes its argv. The password IS plain in `$PASSWORD`. The curl is short-lived (~100 ms) but `/proc/<pid>/cmdline` is readable for that window.
**Mitigation:** use `curl --data @-` and pipe the JSON via stdin. Or `curl -d @<file>` with the JSON pre-built in a 0600 tmpfile under `/tmp`. Or add the cookie+CSRF dance to `python -c` so the password never crosses the curl argv boundary.
**Adjacent issue:** the same line uses shell expansion to embed `$PASSWORD` into JSON — a password containing `"` or `\` breaks the JSON. Use `python -c 'import json,sys; print(json.dumps({"password":sys.argv[1]}))' "$PASSWORD"` or `printf '%s' "$PASSWORD" | jq -R -s '{password: .[:-1]}'`.

### I-11. `scripts/rotate_nui_password.sh` verifies via curl with password in argv
**File:** `scripts/rotate_nui_password.sh:88-91`
**Scenario:** identical pattern to I-10 — the verification curl carries the just-written password in argv. Because this runs on the host, every host-resident process can read the cmdline. Same fix.
**Note:** the script otherwise handles the secret well — `chmod 600`, no logging, hidden read.

### I-12. `apply_pg_cluster_config.sh` runs psql with `$POSTGRES_USER` from the container env, no quoting
**File:** `scripts/apply_pg_cluster_config.sh:33-43`
**Scenario:** the `bash -c '...'` strings include `$POSTGRES_USER` and shell-escaped quoting (`'"'"'nt_trading_ops'"'"','`...). If `POSTGRES_USER` ever contained a shell metacharacter, the inner-bash interprets it. In practice it's hardcoded to `nt_trading_ops`, but a defence-in-depth fix is to use `psql -U "$POSTGRES_USER"` with the env var exported and let psql parse it (already done) — and quote with `printf '%q'` if anything ever interpolates a non-trusted value.

### I-13. Container restart/stop POSTs are gated only by CSRF + cookie
**File:** `nui/manager/manager.py:3998-4020`, `docker-compose.yml:295-330`
**Scenario:** confirmed `docker-socket-proxy` allows `POST /containers/{id}/restart`, `/stop`, `/start` (envs `ALLOW_RESTARTS=1`, `ALLOW_START=1`, `ALLOW_STOP=1`). The manager validates the container name is `[a-zA-Z0-9_.\-]+` — that's permissive enough to hit ANY container the proxy can see, including `nt-v3-postgres`. So an authenticated browser-session attacker can POST `restart` against the postgres container, taking trading down for 10s. There's no "only my own compose project" gate at the proxy. The compose-project auto-detect (`_resolve_compose_project`, `manager.py:3798-3833`) only filters the GET list, not the action POSTs.
**Mitigation:** filter container-name actions to the same compose-project the manager belongs to, server-side, before the proxy POST. Alternatively, switch the proxy to a per-container ACL (impossible with tecnativa — would need an envoy filter or a custom proxy).

### I-14. `cur.execute(f"VACUUM ANALYZE {t}")` is f-string but `t` is from a hardcoded list
**File:** `nui/manager/manager.py:4139`
**Status:** confirmed safe — `tables` list at `:4130` is hardcoded. **Cleared concern.** Listed here only to flag that the pattern (string-formatted SQL identifier) is brittle to future additions; an operator who mistakenly adds a user-controllable table name later turns this into SQLi. Comment-warn or use `psycopg2.sql.Identifier` defensively.

### I-15. Audit rows are best-effort write inside a try/except
**File:** `nui/manager/commands.py:96-104`
**Scenario:** `_write_audit_log` swallows every exception with `log.debug`. If PG is briefly degraded, an operator action proceeds (the runtime mirror still runs) but no audit row exists. The action is invisible to the audit log. For force_exit and kill-switch reset, this is undesirable.
**Mitigation:** for safety-critical actions (force_exit, kill_switch_reset, modify_stop, container restart, pg/migrate, pg/vacuum, pg/backup), refuse to proceed if the audit insert fails. For everything else, keep the swallow.

### I-16. `executescript` in `db.py` silently swallows per-statement errors
**File:** `nui/manager/db.py:169-178`
**Scenario:** the `pg_migrate` endpoint (`manager.py:4299`) re-applies init SQL via `db.executescript(f.read_text())` which delegates here. Per-statement errors are caught and only logged at WARNING. A partial migration looks "applied" via the API response (`manager.py:4317`). For an operator-driven migration, partial application without a hard error is dangerous — schema drift can ensue silently. Not a security exploit, but a security-hygiene issue (broken state hides intentional modifications).
**Mitigation:** propagate errors. If an operator wanted continue-on-error, opt-in via a body flag.

---

## 4. Minor findings

### M-1. `_translate_sql` doubles `%` even when no parameters will be substituted
**File:** `nui/manager/db.py:64-69`
**Behaviour:** several call sites pass no params and use `LIKE '...%'` patterns (`manager.py:2038`, `:2872`, `:2902`, `:3486`). Because `_execute` passes `None` to psycopg2 when params are empty (`db.py:104`), psycopg2 does NOT do `%`-substitution — meaning `%%` is sent literally and the LIKE matches *nothing*. **This is a functional bug, not a security issue**, but worth flagging — endpoints that should return account/notify metadata silently return empty.
**Mitigation:** pass the empty tuple consistently, or skip `replace('%', '%%')` when there are no `?` placeholders. Better: only escape `%` when also performing parameter substitution.

### M-2. `__system__` capability checks use a literal string in metadata that can be set without RBAC
**File:** combined with I-1.
**Status:** noted as part of I-1's mitigation.

### M-3. CSRF cookie is rotated on every refresh but old CSRF token isn't blacklisted
**File:** `nui/manager/manager.py:686-694`
**Status:** the double-submit CSRF requires `cookie==header`; rotation still requires the attacker to know both the new cookie value AND the new header. SameSite=strict + HttpOnly session cookie means CSRF is double-defended. Old CSRF tokens are still valid in principle (no jti), but an attacker without access to the cookie jar can't use one. Acceptable.

### M-4. `Authorization: Bearer` is accepted in addition to cookie auth
**File:** `nui/manager/auth.py:187-196`
**Note:** an authenticated client can also use a Bearer token. CSRF is not required when no cookie is sent (some routers skip the CSRF dep entirely if Authorization is used) — but in this codebase every `Depends(require_csrf_token)` runs unconditionally before `require_auth`, so CSRF gates **all** state-changing routes regardless of auth method. Verified by reading dependency declarations on POST/DELETE handlers. Acceptable.

### M-5. `NAUTILUS_UI_HTTPS` defaults to `false`; Secure flag is omitted in dev
**File:** `nui/manager/auth.py:166`, comments at `:163-165`
**Status:** documented; in production operator MUST set `NAUTILUS_UI_HTTPS=true`. Suggest: at startup, log a HARD WARNING (not info) that `_HTTPS=false` and that production deployment requires TLS termination. Better: detect bind address `0.0.0.0` AND `_HTTPS=false` AND refuse to start unless `NAUTILUS_UI_ALLOW_INSECURE=1` is also set.

### M-6. `verify_token` exception detail leaks specifics in 401 body
**File:** `nui/manager/auth.py:157-158`
**Status:** error string `f"Unauthorized: {e}"` reveals "expired" vs "invalid signature" vs "wrong token type" — a small amount of info. An attacker probing a token can distinguish "token shape valid, expired" from "token shape valid, signature wrong". Marginal. **Mitigation:** return a single generic "Unauthorized" string and log the detail server-side.

### M-7. `auth.py` `_login_attempts` is process-local
**File:** `nui/manager/auth.py:78`
**Note:** if the manager ever runs > 1 worker (currently `workers=1` per `manager.py:4917`, good), the rate-limit becomes per-worker not per-process. Already enforced as `workers=1`; if it ever changes, this becomes a real bypass.

### M-8. `_get_dashboard_html` has `Cache-Control: no-store` but `static/` files don't
**File:** `nui/manager/manager.py:2510-2515`, `app.mount("/static", StaticFiles...)` at `:564`
**Status:** static JS/CSS uses cache-bust query string (`_v3_cache_bust`), so cache-busting is at the URL level, not header. Acceptable.

### M-9. Telegram secret mounting paths are RW or RO?
**File:** `docker-compose.yml:246-263` (manager), `:537-538` (telegram-relay), `:454-455` (backup-scheduler)
**Confirmed RO:** scheduler bind-mounts `nautilus_ui_password.secret:...:ro`. Manager's secrets are `secrets:` (Docker-managed, mounted RO at `/run/secrets/*` by Docker's default). Telegram-relay has `./relay_state:/relay_state:rw` which is intentional (writes its chat-id). Acceptable.

### M-10. Manager has no cgroup CPU limit
**File:** `docker-compose.yml:280-292`
**Note:** `mem_limit: 512m` is set but no CPU limit. A runaway query/SSE-burst could consume all host CPU. Suggest `cpus: "2.0"` for defence-in-depth.

---

## 5. Cleared concerns (verified safe — saves the next reviewer time)

- **JWT algorithm confusion**: `verify_token` recomputes HMAC-SHA256 over the b64 header+body and compares. The token's `alg` header is read but never inspected — so an attacker forging `alg: none` or `alg: HS512` doesn't change the verification. ✓ (`auth.py:148-150`)
- **JWT signature comparison is constant-time**: `hmac.compare_digest(sig, expected)`. ✓ (`auth.py:149`)
- **CSRF compare is constant-time**: `hmac.compare_digest(cookie_val, header_val)`. ✓ (`auth.py:183`)
- **Password compare is constant-time**: `hmac.compare_digest(provided.encode(), UI_PASS.encode())`. ✓ (`manager.py:605`)
- **Cookie flags**: `nautilus_session` and `nautilus_refresh` both `httponly=True`; `nautilus_csrf` is HttpOnly=False (intentional for double-submit). All three use `samesite="strict"`. `secure=_HTTPS` (operator must set in prod). All paths/TTLs consistent across login + refresh flows. ✓ (`manager.py:618-651`, `:677-708`)
- **Refresh-cookie path scoping**: `_REFRESH_COOKIE_PATH = "/api/v1/token"` so the refresh cookie never leaves the browser except on `/token/login` or `/token/refresh`. ✓ (`auth.py:174`)
- **CSRF coverage on state-changing endpoints**: I cross-walked every `@app.post`, `@app.delete`, `@app.put` decorator (35 routes) against `Depends(require_csrf_token)` — every state-changing route except `/token/login` and `/token/refresh` is gated. Login/refresh are intentional bootstraps; they validate password / signed JWT respectively and rate-limit on login. ✓
- **No GET that mutates state**: spot-checked the controversial-sounding GETs (`/api/v1/admin/heartbeats/clear` is POST per `:4027`, NOT GET; `/api/v1/admin/manager/restart` is POST per `:4053`; `/api/v1/admin/orphans/purge` is POST per `:4873`). ✓
- **SQL parameterisation**: every `cursor.execute` / `db.execute` I read in `manager.py`, `commands.py`, `db.py`, `pg_endpoints.py`, `pg_trades.py` passes user values as positional parameters (`?` for the shim → `%s`). String-concat into SQL is limited to: (a) hardcoded constants (`_PG_COLS`, `tables` list), (b) `f"... ({placeholders}) ..."` where `placeholders` is `",".join(["?"]*len(input_list))` and `len(input_list)` is the only thing that varies — safe. ✓
- **`_translate_sql` `%` escaping**: confirmed `replace('%','%%')` happens BEFORE `?→%s` substitution, so the literal `%s` introduced by translation is not double-escaped. Functional bug exists when no params are passed (M-1) but no SQLi. ✓
- **`pg_migrate`'s `executescript` does not parse SQL**: it splits on `;` (the regex `r';\s*'`). This is naive — a `;` inside a string literal would cause incorrect splits. **But** the only call site is `pg_migrate` reading `*.sql` files from `/app/db/pg_init/` (image-baked, not operator-supplied). No SQLi vector via this path. Caveat: an attacker with FS write to the image (would need root inside the container — `read_only: true`, `cap_drop: ALL`, `USER nautilusui`) could put a malicious .sql there. Acceptable risk in current threat model.
- **XSS via React JSX**: zero `dangerouslySetInnerHTML` in app code; only React-internal vendor JS contains it. All operator-controlled strings (log messages, audit details, notification body, recon detail, error messages, strategy display_name, container name) flow through React text rendering — auto-escaped. ✓
- **innerHTML in `nt_data.js`**: 4 call sites; lines 306 (static SVG icons), 1067 (static template followed by `.textContent = title`), 1191 (clear with `""`), 1193 (static container-logs modal template followed by `titleEl.textContent = ...`). No user data interpolated into innerHTML strings. ✓
- **`ui_assets.py` server-rendered HTML**: confirmed the entire `_get_dashboard_html_v3` output is a raw `r"""..."""` template plus a `_v3_cache_bust()` MD5-prefix injected via Python f-string. No request-derived data interpolated. ✓
- **Container privileges**: `manager` has `read_only: true`, `cap_drop: ALL`, `no-new-privileges:true`, `USER nautilusui` (uid 1000). `telegram-relay`, `health-monitor`, `binance-data-updater`, `cdc-translator` similarly hardened. `redis` has `cap_drop: ALL`, runs as `1000:1000`. ✓
- **Secrets are RO into containers**: confirmed via `docker-compose.yml`. Manager, telegram-relay, cdc-translator, binance-data-updater all use the `secrets:` block; Docker mounts those at `/run/secrets/*` RO automatically. Backup-scheduler explicitly bind-mounts only the two secret files it needs (`nautilus_ui_password.secret` and `.pgpass.cold-archive`) read-only — good least-privilege. Other strategy/operator secrets (Binance keys etc.) are NOT mounted into the manager. ✓
- **No password in subprocess argv (manager-side)**: pg_backup uses `pg_dump` with password supplied via `PGPASSWORD` env to the subprocess child — explicitly documented at `manager.py:4191-4193`. argv is clean. ✓
- **`/api/v1/admin/container-logs?container=...` validates name** with `re.fullmatch(r"[a-zA-Z0-9_.\-]+")` before sending to the proxy. ✓ (`manager.py:907`) (the action POSTs do the same — but see I-13 for the project-scope gap.)
- **`/api/v1/admin/logs/archive?hours=...` is bounded** by FastAPI Query `ge=1, le=168`. ✓ (`manager.py:4072`)
- **Public endpoints don't touch PG**: `/ping`, `/version`, `/health` return static JSON. `/api/v1/admin/health` requires auth. ✓
- **Manager port binds to 127.0.0.1 by default**: `${NT_V3_MANAGER_HOST_BIND:-127.0.0.1}:8095`. ✓ (`docker-compose.yml:245`)
- **CORS is restricted**: default is `http://localhost:8095` only — operator must explicitly opt to broaden. ✓ (`manager.py:569`)
- **Server-version banner stripped**: `Server: NautilusUI` middleware + uvicorn `server_header=False`. ✓ (`manager.py:586,4917`)
- **OpenAPI / docs disabled**: `docs_url=None, redoc_url=None, openapi_url=None`. ✓ (`manager.py:557-559`)
- **HSTS / X-Frame-Options / X-Content-Type / Referrer-Policy / Permissions-Policy headers** set on every response. ✓ (`manager.py:577-587`)

---

## 6. Out-of-scope risks (file as ops items)

These are real but not security-bugs-in-code; they belong to the next operator-runbook update:

- **Single-password operator model (no MFA, no per-user identity).** The `admin_session` endpoint hard-codes `user="operator"`, `mfa_ok=False`. For a live-trading platform, the lack of MFA on the kill-switch/force-exit surface is the biggest "human risk multiplier" finding. Consider WebAuthn or TOTP on the dashboard before scaling beyond one operator.
- **No webserver in front of FastAPI.** `uvicorn` is exposed directly on `127.0.0.1:8095`. If the deployment ever fronts this externally, put nginx/Caddy in front for: (a) TLS termination (b) request body size cap (c) HTTP/2 (d) X-Forwarded-For + IP-allowlist (e) WAF rules.
- **`_translate_sql` LIKE pattern bug (M-1) functionally returns empty results** for several admin endpoints (`/notifications/config`, `/account-state`, `/reports/account`). Tickets to file: re-confirm those endpoints actually return populated data in production (the V3 dashboard tabs may be silently empty).
- **No structured-log pipeline** for `nui_audit_log` to a second store. With C-1 unmitigated, a dedicated logfile (`/tmp/audit.jsonl` flushed on every write, then logrotated to host) gives a forensically useful second copy. Easy 30-min change.
- **`ALLOW_START`, `ALLOW_RESTARTS`, `ALLOW_STOP` on the docker-socket-proxy** is the right knob for restart/stop UI buttons but means "manager process can restart any container the daemon shows it" — including postgres. See I-13.
- **Backup retention via host bind-mount `./backups`** has no encryption-at-rest configured. PG dumps contain account state, balances, and order events. If the host disk is ever mishandled (decommissioned drive, cloud snapshot leak), the dump is plaintext. Encrypt at the FS layer or use age/gpg-encrypted dumps.
- **JWT signing secret is either `NAUTILUS_UI_SECRET` env (dev), `NAUTILUS_UI_SECRET_FILE` Docker secret (prod), or an ephemeral random value (last-resort).** The "unset → ephemeral" fallback is documented and noisy (`auth.py:40-44`) but means a misconfigured deploy still boots — sessions invalidated on every restart but no error. Consider failing closed: refuse to start without a persistent secret in prod (gate by `NAUTILUS_UI_ENV=production`).

---

## 7. Verdict

**Safe to run live trading after C-1 + C-2 are mitigated, with I-1 / I-3 / I-4 / I-13 closed in the next session.** The platform has done the basics correctly — the remaining gaps are operational-risk concentration around the audit trail, the lack of revocation, and a handful of "this should require a typed confirmation" buttons. None of the gaps I found is a remote-exploit primitive in the current code.
