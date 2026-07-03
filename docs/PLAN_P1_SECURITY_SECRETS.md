# PLAN_P1 — Phase 1: Security & Secrets (v2 Hardening Engagement)

**Date:** 2026-07-03 · **Status:** PLAN COMMITTED — implementation not started
**Entry criteria:** Phase 0 merged (PR #109, main `e150d4b`). **Exit criteria (mission):** written threat model with findings+fixes; no secret discoverable anywhere; Binance keys confirmed minimal-scope + no-withdraw; key rotation demonstrated without downtime.
**Method per item:** this plan → failing test → NT Core validation → fix + `FIX_LOG_P1.md` entry → validation → one commit `[P1-NN]: title — Tests: N/N passing`. Never bundle items.

Phase 0 found the heavy Phase 1 surfaces already largely built (secrets hygiene §8 P5 HANDLED-w/-UNKNOWNs, auth/SQL §8 P6 HANDLED) — so this phase is **verify-and-close + 3 concrete fixes**, sized to also pre-stage Phase 2 (P1-07). Capital-safety items from Phase 0's top-24 are explicitly NOT pulled into this phase (see Non-goals).

Items ordered by risk/dependency. LIVE = needs venue/running-system access; CODE = pure code/test.

---

## P1-01 — Binance API key scope: trade-only / no-withdraw / IP-restricted + zero-downtime rotation — LIVE — M

**Problem (evidence):** Key scope has never been verified (Phase 0 §8 P5 UNKNOWN → `OPEN_QUESTIONS.md` Q1). A withdraw-enabled or non-IP-locked key is the single largest fund-loss vector in the system and requires zero code to exploit.
**Current behavior:** Keys load from Docker secret files with env fallback — `nui/sdk/venue_binance.py:257-270` (`load_credentials`, defaults `/run/secrets/binance_api_key|_secret`); overlays remap per mode `binance_${BINANCE_MODE:-demo}_api_key` → target (`strategies.d/s5-elliot-v5ho-30m.yml:53-56`; secret decls `docker-compose.yml:79-86`). Nothing anywhere asserts scope; no rotation procedure documented (`docs/OPS_RUNBOOK_v2.md` has no rotation/flatten section — Phase 0 §2 item 5).

**Fix specifics — pinpointed:**
1. **New function `assert_key_restrictions()` in `nui/sdk/venue_binance.py`** (place after `load_credentials`, ~line 271): signed `GET /sapi/v1/account/apiRestrictions` (spot base URL; signing helper exists in the same module's request path). Assert `enableWithdrawals is False` and `ipRestrict is True`; return the raw payload for evidence logging. On assertion failure: raise (fail-closed) with a message naming the offending flag.
2. **Wire into the runner boot gates:** `Nautilus_Strategies/strategies/run.py` inside `run_dbv3_startup_gates` (`run.py:2075-2194`) as a new gate after the PG round-trip gate — **live mode only** (`--live`; demo/testnet keys don't expose sapi restrictions reliably), controlled by config key `require_key_scope_check` (default `true` when live) added to the runner allowlist near `run.py:185-202`.
3. **Rotation runbook:** new section in `docs/OPS_RUNBOOK_v2.md` — populate the new value into `secrets/binance_live_api_key.secret`/`_secret.secret` → `docker compose up -d --no-deps <strategy>` one container at a time (secrets are file-mounted; `load_credentials` re-reads at boot) → verify reconnect via NT connect log + `/api/v1/diagnostics/account-state` (`nui/manager/routers/diagnostics.py:55`).
4. **One-time live evidence artifact** for both key sets (demo + live) stored under `docs/sys_docs/_evidence/2026-07/p1-01-apirestrictions.md` (redact key IDs, keep boolean flags).

**Acceptance tests:** `NS/tests/test_p1_key_scope_gate.py::test_gate_fails_closed_on_withdraw_enabled` (stubbed apiRestrictions payload with `enableWithdrawals=true` → boot gate raises); `::test_gate_skipped_in_demo_mode`; `::test_gate_passes_on_compliant_payload`. Restart coverage: rotation drill on one live strategy container documented in the runbook with before/after connect-log evidence.
**NT Core validation:** custom-justified — key provisioning is operator/venue-side; NT core's `BinanceHttpClient` signing (`nautilus_core/nautilus_trader/adapters/binance/http/client.py`) is reused for the signed call rather than reimplementing HMAC.
**Files expected to change:** `nui/sdk/venue_binance.py` (+~40 lines), `Nautilus_Strategies/strategies/run.py:2075-2194` region (+gate) & `:185-202` (allowlist key), `docs/OPS_RUNBOOK_v2.md`, new test file.
**BLOCKED on operator:** Q1 — authorize the live apiRestrictions calls and any venue-side changes (disable withdraw / add IP allow-list) they reveal.

---

## P1-02 — Composed-system threat model + compose-invariant tests — CODE — M

**Problem (evidence):** Mission requires a composed-system threat model; none exists. Trust topology is real: `nautilus-net` main zone / external `strategy-net` (manager only) / internal-only `backup-net` isolating the `EXEC=1` proxy (`docker-compose.yml:31-46`); asymmetric socket proxies — lifecycle-only `EXEC=0, POST=1, ALLOW_RESTARTS/START/STOP=1` (`docker-compose.yml:324-343`) vs backup `EXEC=1` (`:377-407`). The -1003 sidecar SPOF froze the fleet twice (Phase 0 §8 R8).
**Current behavior:** boundaries implemented but never adversarially modeled; nothing prevents a future compose edit from silently widening a proxy scope.

**Fix specifics — pinpointed:**
1. **New `docs/sys_docs/THREAT_MODEL_v2.md`** with four required sections: (a) inter-container trust matrix (who reaches PG/Redis/proxies; strategy-net vs nautilus-net reachability), (b) key scope (imports P1-01 evidence), (c) rate-limit abuse (sidecar SPOF `ops/instrument_provider/server.py:41,121-131`; adapter quotas `nautilus_core/.../binance/factories.py:130-146`; fleet-restart weight gate `scripts/fleet-restart.sh:22-25`), (d) fund-movement paths (order-submission surface; socket-proxy `POST=1`+`ALLOW_*` lifecycle abuse — a compromised manager can restart/stop containers via `docker-socket-proxy` but cannot exec; withdraw path exists ONLY if P1-01 finds withdraw-enabled keys).
2. **New `NT-V3/tests/test_p1_trust_boundaries.py`** parsing `docker-compose.yml` (yaml.safe_load, no docker needed) asserting the invariants the model depends on: `docker-socket-proxy` env has `EXEC=0`; `backup-net` has `internal: true`; only `backup-socket-proxy`+`backup-scheduler` attach to `backup-net`; **no `binance_*` secret is attached to `manager`, `telegram-relay`, or `health-monitor` service blocks** (closes discovery UNKNOWN U3); `instrument-provider` gains `restart: unless-stopped` (Phase 0 headline #9 — one-line compose fix folded in here).
3. **One-line compose fix:** add `restart: unless-stopped` to `instrument-provider` (`docker-compose.yml:589-641` block) — justified in the threat model's availability section (sidecar SPOF).

**Acceptance tests:** the invariant test above (each assertion is one test fn, all failing first against a mutated fixture); threat-model doc reviewed by operator.
**NT Core validation:** custom-justified (deployment topology).
**Files:** new `docs/sys_docs/THREAT_MODEL_v2.md`, new `tests/test_p1_trust_boundaries.py`, `docker-compose.yml` (instrument-provider restart line only).

---

## P1-03 — JTI session-revocation fail-open under Redis outage — CODE — S/M

**Problem (evidence):** `_require_authed` **fails open**: revocation check is skipped both when Redis errors (`nui/manager/manager.py:196-199` — `except Exception → log.warning("[auth] Redis revocation check failed (fail-open)")`) and when `_redis_revoke is None` (never assigned, `manager.py:181,191`). A revoked session token (logout → `nui/manager/routers/auth.py:232-239`) is silently accepted for its full JWT lifetime during any Redis outage, with **no alert and no audit record** (discovery UNKNOWN U2: confirmed no out-of-band alert exists). Violates `feedback_safety_state_fail_closed_on_outage`.
**Current behavior:** Redis down ⇒ warning log line only ⇒ revoked JWT authorizes.

**Fix specifics — pinpointed (recommended variant: fail-closed with bounded grace; operator decision D1 may select alerting-fail-open instead):**
1. **`nui/manager/manager.py:184-200` (`_require_authed`)**: replace the `except Exception` branch with: increment a module-level `_revoke_check_fail_streak`; if streak ≤ N (N=3, ~one poll cycle) allow with `log.error` (grace, avoids flapping lockout); beyond N raise `HTTPException(503, "auth revocation store unavailable")`. Reset streak on success. Treat `_redis_revoke is None` after lifespan startup the same way (currently a permanent silent bypass if Redis was down at boot — `lifespan()` assigns it, `manager.py:265-295`).
2. **Audit + alert on degradation:** on first failure of a streak, insert a `nui_audit_log` row (writer helpers in `nui/manager/db.py`) and emit an SSE `system` notice via `_broadcast_sse` (`nui/manager/sse_state.py`) so the Health page shows auth-degraded; optionally a `notification_events` row for Telegram.
3. **Lifespan reconnect:** add a retry/rebind of `_redis_revoke` in the background poller so a Redis blip self-heals without a manager restart.

**Acceptance tests:** `NT-V3/tests/test_p1_jti_revoke_failclosed.py::test_revoked_jti_rejected_when_redis_up`; `::test_redis_outage_beyond_grace_returns_503`; `::test_grace_window_allows_and_audits`; `::test_redis_none_at_boot_not_permanent_bypass`. Restart coverage: assert behavior identical after simulated `lifespan()` restart (revocation store rebind).
**NT Core validation:** custom-justified — NUI auth layer; NT core has no session concept.
**Files:** `nui/manager/manager.py:181-200,265-295`, `nui/manager/routers/auth.py:232-239` (no change expected; verify revoke path writes survive), new test file.
**BLOCKED on operator:** decision **D1** — fail-closed-with-grace (recommended) vs alerting-fail-open. Availability trade-off: fail-closed can lock operators out of the dashboard during a Redis outage (Telegram command lane is unaffected — relay uses PG, not Redis).

---

## P1-04 — Cross-repo dsn.py drift: phantom NS mirror — CODE — S

**Problem (evidence):** In-repo drift is closed: 5 byte-identical `dsn.py` copies, SHA256 CI gate (`scripts/sync_dsn_resolver.sh`, `tests/test_dsn_resolver_drift.py` — verified all `5e459da4…`). But `scripts/sync_dsn_resolver.sh:17-19` documents an NS-side mirror `strategies/shared/dsn.py` synced "manually at NS commit time" — **no `dsn.py` exists anywhere under `/home/neelesh/Nautilus_Strategies`** (verified). Either the doc is stale (strategies resolve DSN via the bind-mounted `/app/sdk/dsn.py`) or a required mirror was deleted (un-CI'd credential-drift surface). Discovery UNKNOWN U1.
**Current behavior:** cross-repo resolution path undocumented-at-truth; script comment misleads the next maintainer into hand-creating an unsynced copy.

**Fix specifics — pinpointed:**
1. **Resolve U1 first** (bounded trace): grep NS for the DSN import chain — expected `from sdk.dsn import read_pg_dsn` / `read_pg_dsn()` usage in `NS/strategies/run.py` and `shared/` (the sdk is mounted at `/app/sdk` per overlay volumes, `strategies.d/*.yml`). Confirm at runtime with one container: `docker exec <strategy> python -c "import sdk.dsn, inspect; print(inspect.getsourcefile(sdk.dsn))"`.
2. **If bind-mount is the truth (expected):** rewrite `scripts/sync_dsn_resolver.sh:17-19` comment to state NS has NO mirror by design (single canonical copy via /app/sdk), and add `NS/tests/test_no_dsn_mirror.py` asserting `strategies/shared/dsn.py` does not exist (prevents an unsynced copy from ever being introduced — imports would shadow `/app/sdk`).
3. **If a mirror is required (unexpected):** add it back via a cross-repo SHA256 gate mirroring `test_dsn_resolver_drift.py` in NS `tests/`, and extend `sync_dsn_resolver.sh` with an opt-in `--ns-root` flag (anti-drift rule: coordinated 2-repo PR).

**Acceptance tests:** per branch above — `test_no_dsn_mirror.py` (or NS drift-gate test).
**NT Core validation:** custom-justified.
**Files:** `scripts/sync_dsn_resolver.sh:16-19`, new NS test; possibly `NS/strategies/shared/` + `NT-V3/tests/test_dsn_resolver_drift.py` if branch 3.

---

## P1-05 — Least-privilege audit: PG role grants + secret-mount matrix — LIVE+CODE — M

**Problem (evidence):** Network/proxy layer is split (P1-02) but **DB-grant least-privilege was never audited**. Roles that exist: `nt_trading_ops` (compose `docker-compose.yml:162-165` — the role every platform service's DSN uses), `strategy_user` (timeouts only, `postgres/init/00_cluster_config.sql:57-63`; created out-of-band per `:72`), `backup_user` (`pg_read_all_data`, `:76-77`). Whether relay/health-monitor/manager could be read-only (or already are), and which role each container's DSN actually resolves to, is unverified. Q3 (live `idle_in_transaction_session_timeout` for strategy_user) rides along.
**Current behavior:** presumed single writer-role for most services; grants matrix unknown.

**Fix specifics — pinpointed:**
1. **Live evidence capture** (read-only): `\du`, `SELECT grantee, table_name, privilege_type FROM information_schema.role_table_grants WHERE table_schema='public' ORDER BY 1,2;`, and `SELECT rolname, setting FROM pg_db_role_setting JOIN pg_roles ON oid=setrole... ;` for the timeout (closes **Q3**). Store redacted output at `docs/sys_docs/_evidence/2026-07/p1-05-pg-grants.md`.
2. **Expected-matrix test:** `NT-V3/tests/test_p1_least_privilege.py` — (a) compose-parse: `binance_*` secrets only in `strategies.d/*` overlays, never in platform services (overlaps P1-02 test — share the fixture); scheduler mounts exactly 2 secrets (`docker-compose.yml:466-470`); (b) grants matrix as a checked-in `docs/sys_docs/_evidence/.../expected_grants.yaml` asserted against the captured artifact (regeneratable via a `scripts/dump-pg-grants.sh` helper so the test is re-runnable).
3. **Remediation (if audit finds over-grant):** each finding becomes its own follow-up item (never bundled): e.g. `REVOKE INSERT/UPDATE/DELETE ... FROM <role>` in a new `postgres/init/51_least_privilege.sql` + matching live `ALTER`/`REVOKE` applied via the pg/migrate admin path (`nui/manager/routers/admin.py:710`).

**Acceptance tests:** matrix test above; failing-first via a deliberately-wrong expected_grants fixture.
**NT Core validation:** custom-justified.
**Files:** new `scripts/dump-pg-grants.sh`, `tests/test_p1_least_privilege.py`, evidence files; possible `postgres/init/51_least_privilege.sql`.
**Partly LIVE:** needs a read-only psql session against `nt-v3-postgres` (same access Phase 0 §5 used).

---

## P1-06 — Reject (not warn) malformed safety-class relay events — CODE — S/M *(operator scope call D2: keep in P1 or defer to Phase 9)*

**Problem (evidence):** Relay event validation is deliberately warn-only: "TypedDicts here are documentation only — no runtime enforcement except the `_EVENT_REQUIRED_KEYS` warning" (`ops/telegram-relay/event_schema.py:33-34`); required-keys map `:264`, checker returns missing-list `:410-413`, consumed by `relay.on_event()` (call site to pin at implementation — the checker fn at `:389-413`). A malformed kill/halt/force_exit event silently degrades to a warning and may format/forward incorrectly — a control-integrity hole on the fund-touching path.
**Current behavior:** missing required keys ⇒ warn ⇒ continue to formatter.

**Fix specifics — pinpointed:**
1. **`ops/telegram-relay/event_schema.py`**: add `SAFETY_EVENT_TYPES: frozenset[str]` (kill-switch, force_exit lifecycle, risk_halt, daily-loss classes — enumerate from `_EVENT_REQUIRED_KEYS` keys at `:264`).
2. **`relay.on_event()`** (in `ops/telegram-relay/relay.py`): when `missing := validate(...)` is non-empty AND `event_type in SAFETY_EVENT_TYPES` → do NOT format/forward; write a quarantine row (PG `events` table, `category='quarantined_event'`, payload + missing keys — durable, survives relay restart) and send a single operator alert naming the event type + missing keys. Non-safety events keep warn-and-continue.
3. Keep the existing `alternates` shape-discrimination logic (`:395-408`) untouched.

**Acceptance tests:** `NT-V3/tests/test_p1_safety_event_reject.py::test_kill_event_missing_key_quarantined_not_forwarded`; `::test_info_event_missing_key_warns_and_passes`; `::test_quarantine_row_survives_relay_restart` (PG-backed, not in-memory).
**NT Core validation:** custom-justified (relay contract).
**Files:** `ops/telegram-relay/event_schema.py` (+frozenset), `ops/telegram-relay/relay.py` (on_event branch), new test.

---

## P1-07 — Phase 2 (DB integrity/schema) plan stub — CODE — S (prep-only, no code)

Deliverable: `PLAN_P2` skeleton seeded from Phase 0 §6.3's ranked removal list — dead 01/11 table cluster (fills, order_attempts, position_snapshots, strategy_state, ab_test_results, legacy audit_log — prereqs: repoint `nui/manager/routers/trades.py:445` audit write → `nui_audit_log`; delete dead readers `nui/manager/pg_endpoints.py:429-438` + pnl_decomposition endpoint; trim `NS/strategies/run.py:2210-2220` boot checks), legacy `commands` table + `GET /strategies/{sid}/commands` repoint (`nui/manager/routers/strategies_2.py:513-524` → `nui_commands`, Plan 15 M-CL6), `command_log` (writer `ops/telegram-relay/commands_writer.py:301-327`), `order_book_snapshots` + bridge writer (`NS/shared/nui_bridge_actor.py:2160-2192,6338-6435`), `queue_fill_alerts`→events. **Gated on Q24 approval.** No test; acceptance = operator-approvable Phase 2 item list.

---

## Blocked-on-operator register

| # | Decision | Items |
|---|----------|-------|
| Q1 | Authorize live `apiRestrictions` checks + any venue-side key changes | P1-01 |
| D1 | JTI revocation: fail-closed-with-grace (recommended) vs alerting-fail-open | P1-03 |
| D2 | P1-06 in Phase 1 vs defer to Phase 9 | P1-06 |
| Q3 | Live read-only psql session for grants/timeout capture | P1-05 |
| Q24 | Approve §6.3 removal list | P1-07 / Phase 2 |

## Non-goals (deferred, with owning phase)

G0/ISOLATED rollout (concurrent track, Q23) · recon zombie-node / gap-through-stop / in-flight recovery (Phase 4) · MARK-price floors, float→Decimal, slippage caps (Phase 5) · notional caps in demo, account-level margin gate, PG-outage entry pause (Phase 6 — P1-03 covers *auth* fail-open only) · image pinning/digest drift, watchdog scheduling, STRATEGY_MODE↔BinanceEnvironment assertion (Phase 7) · dead command/table removal execution (Phase 2/9) · chaos/kill-9 tests (per-subsystem, Phases 4-7) · exhaustive log-corpus secret audit (stretch only, unbounded without a corpus).

## UNKNOWN register (phase-local)

- **U1** (→P1-04): actual NS DSN resolution path at runtime — determines comment-fix vs cross-repo gate.
- **U2** (→P1-03): CONFIRMED during discovery — no out-of-band alert exists for revocation-store outage; fix includes one.
- **U3** (→P1-02): Binance secrets in non-strategy containers — spot-check says no; becomes a standing invariant test.
- **Q1/Q3**: live checks, see register above.

## FIX_LOG

Append-only implementation record: [`FIX_LOG_P1.md`](FIX_LOG_P1.md). A fix in code without a FIX_LOG entry is a process violation → revert and redo through the loop.
