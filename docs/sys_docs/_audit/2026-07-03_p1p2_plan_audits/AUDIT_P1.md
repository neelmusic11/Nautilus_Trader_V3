# ADVERSARIAL PLAN AUDIT — PLAN_P1 (Phase 1: Security & Secrets)

**Auditor stance:** READ-ONLY, adversarial. Every citation below re-verified against actual source on `plan/phase1-security-secrets`, `main`, `feat/g0-canary-s4`, and live `nt-v3-postgres`. Plan text is treated as untrusted.

---

## P1-01 — Binance API key scope check + zero-downtime rotation — **REWORK**

### 1. CORRECTNESS
- **The signing-reuse premise is false at source.** The plan says the gate will use "signing helper exists in the same module's request path" AND (NT Core validation section) "NT core's `BinanceHttpClient` signing… is reused." These are two *different, contradictory* claims. In reality `nui/sdk/venue_binance.py` already has a **complete standalone stdlib signer** — `_make_signer` (`venue_binance.py:201-222`, HMAC/Ed25519/RSA) and `_signed_get` (`:224-242`). The correct implementation reuses THIS, not `BinanceHttpClient`. See NT-CORE lens for why `BinanceHttpClient` is the wrong tool.
- **`apiRestrictions` is a SPOT sapi endpoint; the fleet is futures-only.** `GET /sapi/v1/account/apiRestrictions` lives on the spot base (`api.binance.com`). `venue_binance.py` already models spot base URLs (`LIVE_SPOT_BASE_URL="https://api.binance.com"`, `DEMO_SPOT_BASE_URL="https://demo-api.binance.com"`, `:67-68`), so a signed spot call is mechanically feasible. **But the plan never verifies `enableWithdrawals`/`ipRestrict` are even returned for a futures-scoped key**, nor that a futures-only key can authenticate against the spot sapi surface at all. If the futures key lacks spot permissions, the call returns `-2015`/`-1022` and the gate **fails closed on a false negative — a fleet-wide live boot block**. UNVERIFIED and unverifiable without the live authorization (Q1).
- **Demo endpoint reality (the plan's own hedge):** plan says "demo/testnet keys don't expose sapi restrictions reliably" and skips demo. Correct instinct — but this means the gate is **never exercised against the running system**, which is 100% `--demo` (confirmed: `nt-v3-s8` runs `run.py --demo`, `docker inspect` Args). The gate delivers **zero protection to the live fleet as currently deployed** and can only be tested by flipping a container to `--live`.

### 2. SYSTEM BLAST RADIUS
- Gate is `--live`-only and `require_key_scope_check` defaults `true`-when-live. Since the fleet runs `--demo`, no immediate blast radius on the running system. **But** the day a container is switched to `--live`, a 404 / permission-error / IP-not-yet-allowlisted on the sapi call becomes a **hard `SystemExit(2)` boot block** (the gate uses the same fail-closed exit path as `run_dbv3_startup_gates`, `run.py` raises `SystemExit(2)`). Fail-closed on an *availability* check that depends on a venue-side allowlist being pre-provisioned is a self-inflicted lockout risk. **Required:** the gate must distinguish "scope is bad" (fail-closed) from "endpoint unreachable/permission-denied/404" (log-loud + operator-gated bypass, not silent `SystemExit`).
- `BINANCE_MODE` defaults to `demo` (`strategies.d/s5-elliot-v5ho-30m.yml:54-59`), so live secrets may not be mounted at all in the current deployment — the gate's `load_credentials()` would return `None` under `--live` if live secret files are absent, another fail-closed edge to handle explicitly.

### 3. NT-CORE COMPATIBILITY
- **`BinanceHttpClient` is NOT usable standalone from `nui/sdk`.** Verified at `nautilus_core/nautilus_trader/adapters/binance/http/client.py:67-106`: its `__init__` requires a `LiveClock`, constructs a Rust `HttpClient(...)` (`:100-105`), and signing goes through `nautilus_pyo3.hmac_signature`/`ed25519_signature` (`:32-33,169-173`). `send_request` is `async` (`:194`) and depends on `msgspec`, `HttpMethod`, the Rust rate-limiter. Importing it into the synchronous, stdlib-only `venue_binance.py` (module docstring: *"Standard library only — no requests/urllib3 dependency"*, `:12`) would drag in the entire async NT runtime and the pyo3 extension. **The plan's stated NT-core validation is therefore wrong and self-contradicting.** Correct approach: reuse the module's own `_signed_get`; the "custom-justified" framing is right but for a different reason (venue-side provisioning), and the `BinanceHttpClient` sentence must be deleted.
- Import topology (`feedback_sdk_relative_import_topology`): `venue_binance.py` is the SDK, loaded in 3 forms. Adding an outward import to `nautilus_trader.adapters.binance` would break under the host-test and `/app/sdk` bind-mount topologies. The self-contained-stdlib design exists precisely to avoid this.

### 4. ORDERING/PREREQS
- Hard-blocked on operator Q1 (correct). P1-02's threat model imports P1-01 evidence → P1-01 must produce the evidence artifact first, or P1-02 ships with an empty "key scope" section.
- **Wrong-target citation:** plan says add `require_key_scope_check` "to the runner allowlist near `run.py:185-202`." That range is `_ALLOWED_EXEC_ENGINE_KEYS` (`run.py:185`), an `nt.exec_engine` section allowlist — NOT a top-level runner-flag allowlist. There is no general runner config allowlist there. The config-key wiring target is unverified/wrong and must be re-pinpointed.

**Required changes:** (a) delete the `BinanceHttpClient`-reuse claim; reuse `_signed_get`/`_make_signer`. (b) Split failure modes: bad-scope = fail-closed; endpoint-unreachable/permission/404/credential-miss = loud-log + operator-gated, never silent `SystemExit`. (c) Re-pinpoint the config-key wiring (the `185-202` allowlist is the wrong structure). (d) State explicitly the gate protects zero live containers until one is moved to `--live`, and add a live smoke step. (e) Verify at implementation whether a futures-scoped key can even read spot `apiRestrictions`.

---

## P1-02 — Composed-system threat model + compose-invariant tests — **APPROVE-WITH-CHANGES**

### 1. CORRECTNESS
- **The "one-line compose fix" is a no-op — the fix is already present.** Plan §2 and §3 both assert `instrument-provider` has *"no restart policy (finding #9)"* and fold in `add restart: unless-stopped`. **Verified false:** `docker-compose.yml:595` inside the `instrument-provider:` block (`:589`) already reads `restart: unless-stopped`. Phase 0 headline #9 is stale, or was fixed after the audit. The proposed test assertion *"`instrument-provider` gains `restart: unless-stopped`"* would **pass trivially against the current file with no fix applied** — a green test that proves nothing (violates `feedback_test_gates_must_be_behavioral`).
- The other invariants are real and hold at source: `docker-socket-proxy` `EXEC=0` (`:340`), `backup-net internal: true` (`:46`), only `backup-socket-proxy`+`backup-scheduler` on `backup-net` (`:373,442`), `EXEC=1` on backup proxy (`:380`). U3 (no `binance_*` secret on manager/relay/health-monitor): the relay block's secrets are `telegram_bot_token`, `telegram_chat_id`, `pg_dsn` only (`:663-666`) — invariant is currently true and worth freezing.

### 2. SYSTEM BLAST RADIUS
- Pure doc + `yaml.safe_load` test (no docker daemon). Zero runtime blast radius. Safe alongside the g0-canary track.

### 3. NT-CORE COMPATIBILITY
- Correctly custom-justified (deployment topology). No NT-core surface. The threat-model's rate-limit section cites `nautilus_core/.../binance/factories.py:130-146` — consistent with Phase 0 §D6 (`factories.py:130-146`), plausible but not re-verified line-exact here (flagged UNKNOWN).

### 4. ORDERING/PREREQS
- Depends on P1-01 evidence (key-scope section). Overlaps P1-05's secret-mount test — plan acknowledges sharing the fixture (good).

**Required changes:** (a) Drop the "add `restart: unless-stopped`" fix — verify-and-freeze instead; convert the test to a genuinely-failing-first invariant by mutating a fixture copy, not the live file. (b) Correct the Phase 0 #9 provenance (it's already satisfied). (c) Re-verify `factories.py:130-146` at implementation.

---

## P1-03 — JTI revocation fail-open under Redis outage — **APPROVE-WITH-CHANGES**

### 1. CORRECTNESS
- Citations **verified exact:** `_require_authed` at `manager.py:184-197`; fail-open `except Exception → log.warning("[auth] Redis revocation check failed (fail-open)")` at `:195-197`; `_redis_revoke: object = None` at `:181`; lifespan rebind at `:265-295` (confirmed `_redis_revoke` assigned in `lifespan`, set to `None` on ping failure, `:290-295`). The fail-open and never-assigned-if-boot-Redis-down bypasses are both real.
- **The 503 does NOT break the SSE cookie path** — SSE authenticates via its own `Cookie(session_token)` at `sse.py:52-58`, independent of `_require_authed`. Good. But `_require_authed` guards **133 usages** across the manager — a 503 beyond grace locks the *entire REST dashboard*, exactly the operator-lockout the plan's D1 flags. Acceptable given Telegram lane is PG-based (verified: relay uses PG LISTEN, no Redis).
- **The threat model is narrower than stated (adversarial catch):** logout's revoke *write* also goes through `_redis_revoke.setex` and fails silently when Redis is down (`auth.py:232-237`). So a token can only enter the revoked set while Redis is UP. The exploit window is: revoke-while-up → Redis-down → revoked-token-accepted. A token revoked *during* the outage was never written, so it isn't in the "silently accepted" set. The fix is still correct and worth doing, but the plan overstates the scenario slightly; the test `test_revoked_jti_rejected_when_redis_up` correctly captures the real precondition.

### 2. SYSTEM BLAST RADIUS
- **Process-local streak is SAFE here:** manager runs `uvicorn.run(..., workers=1, ...)` (`manager.py:764`). The audit prompt's "multiple workers?" concern does **not** apply — single process, single `_revoke_check_fail_streak`. This must be stated as a load-bearing invariant (add a test/assert that workers==1, or the streak logic silently breaks if someone bumps workers).
- Grace window (N=3) prevents flap-lockout on a Redis blip — reasonable. But N=3 "poll cycles" couples to the background poller cadence, which isn't pinned in the plan → grace duration is undefined. Pin it in wall-clock terms.

### 3. NT-CORE COMPATIBILITY
- Correctly custom-justified — NT core has no session concept. Redis DB 1 is isolated from NT-core MsgBus DB 0 (`manager.py:172` comment confirms). No conflict.

### 4. ORDERING/PREREQS
- Independent. D1 operator decision gates the fail-closed-vs-alerting choice — correctly flagged. `nui_audit_log` writer + `_broadcast_sse` both exist (verified `_broadcast_sse` imported at `manager.py:234`).

**Required changes:** (a) Pin grace as wall-clock, not "~one poll cycle" (poller cadence unpinned). (b) Add an explicit `workers==1` assertion/guard — the streak design is single-process-only and silently breaks otherwise. (c) Correct the threat statement: revocation writes also fail during outage, so the exploit precondition is "revoked-while-up, then outage."

---

## P1-04 — Cross-repo dsn.py phantom NS mirror — **APPROVE**

### 1. CORRECTNESS
- **Verified end-to-end.** No `dsn.py` exists anywhere under `/home/neelesh/Nautilus_Strategies` (`find … -name dsn.py` → empty). NS resolves via `from sdk.dsn import resolve_dsn_or_none` (`NS/strategies/shared/universe_discovery.py:42`, `_binance_error_classifier.py:189`) — the bind-mounted `/app/sdk`. The "bind-mount is truth" branch (expected) is correct.
- `scripts/sync_dsn_resolver.sh:17-19` **does** carry the misleading comment about a manual NS-side `strategies/shared/dsn.py` mirror (verified `:14-20`) — the exact hazard the plan targets. The proposed `test_no_dsn_mirror.py` (assert the path does NOT exist) is the right guard: a real `sdk/dsn.py` copy under NS would shadow `/app/sdk` at import time.

### 2/3/4
- Zero runtime blast radius (comment + new negative test). Custom-justified correctly. Runtime-confirm step (`docker exec <strategy> python -c "import sdk.dsn, inspect; …"`) is sound and cheap. No ordering coupling.

**Verdict:** APPROVE as written. Minor: run the one-line runtime confirmation before committing the comment rewrite, to close U1 with a live artifact rather than static inference.

---

## P1-05 — Least-privilege PG grants + secret-mount matrix — **APPROVE-WITH-CHANGES**

### 1. CORRECTNESS
- **The plan's role inventory is materially incomplete — live truth is richer AND worse.** Plan (and Phase 0) name 3 roles: `nt_trading_ops`, `strategy_user`, `backup_user`. Live `\du` shows **7**: also `marketdata_reader`, `marketdata_writer`, `trading_ops_writer` (all `Cannot login`), plus `postgres`. So a reader/writer split is *already partially provisioned* — the plan's "presumed single writer-role for most services" framing is stale.
- **The real, unstated finding:** `nt_trading_ops` is **`Superuser, Create role, Create DB, Replication, Bypass RLS`** (live `\du`). This is the role *every platform service DSN uses* (plan's own words, citing `docker-compose.yml:162-165`). Every service — relay, health-monitor, manager — therefore connects as a **superuser**. That is the headline least-privilege violation and the plan doesn't call it out; its remediation sketch (`REVOKE INSERT/UPDATE/DELETE`) is insufficient against a superuser (grants are bypassed). Remediation must be *role separation* (point services at the already-existing `*_reader`/`*_writer` login-less roles after granting LOGIN, or new scoped roles), not table-grant tweaks.

### 2. SYSTEM BLAST RADIUS
- Evidence-capture is read-only — safe (same access Phase 0 §5 used; confirmed live queries work). **Remediation** (repointing DSNs off superuser) is high blast-radius: every service's DSN secret changes, requires coordinated restart, and a wrong grant matrix = fleet-wide write failures / silent trade-write loss. Plan correctly says "each finding = its own follow-up item," but must state that the remediation is a **separate, drain-checked, live-window change**, not part of the audit item.

### 3. NT-CORE COMPATIBILITY
- Custom-justified (deployment/DB). `admin.py:710` (`pg/migrate` path) verified as the apply channel (`:710` is `@router.post("/pg/migrate")`). Fine.

### 4. ORDERING/PREREQS
- Shares the secret-mount fixture with P1-02 (good). Q3 (live psql) already de-risked — read access confirmed working. **New prereq:** the grants-matrix `expected_grants.yaml` must enumerate all 7 roles, not 3, or the "failing-first" test is built on a wrong baseline.

**Required changes:** (a) Expand role inventory to the live 7; make `nt_trading_ops`-is-superuser the primary finding. (b) State remediation = role separation (grants are moot against superuser), sequenced as a separate live-window item. (c) Base `expected_grants.yaml` on the full live `\du`.

---

## P1-06 — Reject malformed safety-class relay events — **APPROVE**

### 1. CORRECTNESS
- Citations **verified.** `event_schema.py:33-34` warn-only docstring; `_EVENT_REQUIRED_KEYS` at `:264`; `check_required_keys` returns missing-list at `:379-413`. **The call site the plan admits it left unpinned is `relay.py:189`:** `missing = check_required_keys(event_type, data)` → `:190-191` `if missing: log.warning(...)` inside `async def on_event` (`relay.py:178`). Now pinned. The fix (branch on `event_type in SAFETY_EVENT_TYPES` before forwarding) drops cleanly into `on_event` at `:189-191`.
- The `alternates` shape-discrimination logic the plan says to leave untouched is real (`event_schema.py:395-408`) and correctly out of scope.

### 2. SYSTEM BLAST RADIUS
- Quarantine path is PG-backed (`events` table, `category='quarantined_event'`) — durable across relay restart, matching the test `test_quarantine_row_survives_relay_restart`. Non-safety events keep warn-and-continue → no regression to info/telemetry flow. Relay uses PG LISTEN (no Redis), so no cross-coupling with P1-03. Low blast radius. **One catch:** if a malformed *safety* event is quarantined-and-not-forwarded, a genuine kill/halt notification could be *suppressed* from Telegram — the fix trades a mis-formatted alert for a *dropped* alert. The single operator alert on quarantine (plan §2) is the mitigation and MUST be mandatory, not "optional," and itself must not require the missing keys.

### 3. NT-CORE COMPATIBILITY
- Custom-justified (relay contract, no NT-core surface). Correct.

### 4. ORDERING/PREREQS
- Independent. D2 (P1 vs Phase 9) is a scope call, not a technical blocker.

**Verdict:** APPROVE. Make the operator-alert-on-quarantine non-optional and ensure it can render with only `event_type` + missing-keys (never itself depend on the absent fields).

---

## P1-07 — Phase 2 plan stub — **APPROVE**

### 1. CORRECTNESS
- Prep-only, no code. Cross-checked against the actual committed `plan/phase2-db-integrity:docs/PLAN_P2_DB_INTEGRITY.md` — it **already exists and is detailed** (P2-01…, live-verified). So P1-07's "seed a skeleton" deliverable is arguably already satisfied by a concurrent session; P1-07 should be reframed as "reconcile/adopt the existing PLAN_P2" not "create stub."
- Citations spot-checked: `trades.py:445` writes to legacy `audit_log` (verified `:444-448`, `INSERT INTO audit_log`) — a valid P2 repoint target. `sync_dsn`/`admin.py:710` consistent.

### 2/3/4
- No runtime effect. **Ordering caveat verified against P2:** P2-01 (schema-version gate) *itself* says "P2-02 must land first or this gate blocks every boot fleet-wide" — so the removal-list execution P1-07 seeds is correctly gated behind Q24 and behind P2-02. No conflict with P1 items.

**Verdict:** APPROVE. Reframe from "create stub" to "PLAN_P2 already committed on `plan/phase2-db-integrity` — adopt/cross-check it," since the stub already exists.

---

## Summary Table

| Item | Verdict | Top risk |
|------|---------|----------|
| P1-01 | **REWORK** | `BinanceHttpClient`-reuse claim is false/unusable standalone; gate protects zero live containers (fleet is `--demo`); fail-closed `SystemExit` on a venue-provisioning-dependent check = live boot lockout |
| P1-02 | APPROVE-WITH-CHANGES | "one-line fix" is a no-op — `instrument-provider` already has `restart: unless-stopped` (`compose:595`); proposed test passes without any fix |
| P1-03 | APPROVE-WITH-CHANGES | Streak design is single-process-only (relies on `workers=1`, `manager.py:764`) — silently breaks if workers bumped; grace duration unpinned; threat scenario overstated |
| P1-04 | APPROVE | None — verified accurate end-to-end |
| P1-05 | APPROVE-WITH-CHANGES | Role inventory incomplete (7 live, not 3); `nt_trading_ops` is **superuser** used by all services — the real finding, un-flagged; grant-tweak remediation is moot vs superuser |
| P1-06 | APPROVE | Quarantining a safety event could suppress a genuine kill/halt Telegram alert — operator-alert-on-quarantine must be mandatory |
| P1-07 | APPROVE | PLAN_P2 already exists on branch — reframe from "create" to "adopt" |

---

## Cross-Cutting Risks

1. **Stale Phase 0 provenance propagated into fixes.** P1-02's #9 ("no restart policy") is already resolved in `compose:595`. Any plan fix whose *only* justification is a Phase 0 headline should be re-verified at source before implementation — Phase 0 is a snapshot and at least one item drifted (mirrors the P2 plan's own note that migrations 45/46 landed mid-planning).

2. **Fleet is 100% `--demo`.** Confirmed via `docker inspect` (`run.py --demo`). Every `--live`-gated fix (P1-01) and every "no notional cap in demo" concern means P1's live-money-scope items don't touch the running system until a container flips to `--live`. The plan should state, per live item, "protects nothing currently deployed" so the operator doesn't over-trust green tests.

3. **Fail-closed availability traps.** P1-01 (`SystemExit(2)` on any sapi hiccup) and P1-03 (503 lockout) both convert a *dependency outage* into a *self-inflicted lockout*. Both need the same discipline: distinguish "security invariant violated" (fail-closed) from "dependency unreachable" (loud-log, bounded grace, operator-gated bypass). P1-03 does this; P1-01 does not.

4. **`nt_trading_ops` = superuser everywhere** (live `\du`) is a bigger P1-worthy finding than anything the plan foregrounds, and it silently defeats P1-05's table-grant remediation sketch. Recommend elevating.

5. **g0-canary concurrency:** `feat/g0-canary-s4` is a 252-file / +53k-line branch but does **not** touch `venue_binance.py`, `manager.py` auth, or the compose network/proxy blocks (`git diff --stat` grep empty for those). P1 items are unlikely to collide directly, but P1-05 remediation (DSN role changes) and any g0 ISOLATED-margin DSN usage should be sequenced to avoid two concurrent live-DB/DSN mutations.

---

## UNKNOWNs (unverifiable without operator authorization / live action)

- **[P1-01] Does `GET /sapi/v1/account/apiRestrictions` authenticate and return `enableWithdrawals`/`ipRestrict` for a *futures-scoped* key?** Unverifiable without Q1 (live signed call). If futures keys lack spot-sapi permission, the whole gate is a false-negative fail-closed trap. Highest-value unknown.
- **[P1-01] Are live secrets (`binance_live_*`) even mounted today?** `BINANCE_MODE` defaults `demo` (`overlay:54-59`); under `--demo` the live secret files may be absent → `load_credentials()` → `None` under any `--live` flip.
- **[P1-02] `nautilus_core/.../binance/factories.py:130-146` quota lines** — cited from Phase 0, not re-verified line-exact in this audit.
- **[P1-03] Background-poller cadence** that defines the N=3 grace window's wall-clock duration — not pinned in plan; needs source confirmation at implementation.
- **[P1-05] Actual DSN→role mapping per container** — plan says "unverified"; still unverified. `nt_trading_ops` superuser is confirmed; which services use `strategy_user` vs `*_writer` login-less roles requires reading each service's resolved DSN secret (live).
- **[P1-06] Whether any current safety event legitimately omits a "required" key** (i.e. false-positive quarantine risk) — needs a sample of real kill/halt/force_exit payloads before flipping reject-mode on the fund-touching path.
