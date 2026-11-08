# Binance PnL and Rolling Wallet Development Execution Handoff

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development if subagents are available, otherwise use superpowers:executing-plans. Track progress with the checkboxes in this document. Do not implement later phases while Phase 1 is under review.

**Goal:** Start implementation safely on the latest tested NT-V3 lineage, complete Phase 1 end to end, and leave a reviewable checkpoint that replaces misleading account-level PnL displays with fresh Binance-authoritative observations without changing any strategy's capital, sizing, order, or execution behavior.

**Architecture:** Extend the existing signed Binance SDK, DSN/settings systems, PostgreSQL/Alembic security pattern, manager APIs, NUI stores/components, event/SSE transport, health surfaces, and Telegram relay. Add only the observation schema and one read-only, single-writer coordinator required to establish account truth. Phase 1 does not create the strategy wallet, ledger-posting, reservation, or compounding systems.

**Tech stack:** Python 3.12, FastAPI, PostgreSQL/Alembic, psycopg2, Docker Compose, React JSX/Babel, Playwright, pytest, and the existing local NautilusTrader runner/core build.

**Authoritative design:** [2026-10-25-binance-pnl-rolling-virtual-wallet-design.md](../specs/2026-10-25-binance-pnl-rolling-virtual-wallet-design.md)

**Full audited plan:** [2026-10-25-binance-pnl-rolling-wallet-phased-implementation.md](2026-10-25-binance-pnl-rolling-wallet-phased-implementation.md)

**Next-session prompt:** [NEXT_SESSION_PROMPT.md](../startup/binance-pnl-rolling-wallet/NEXT_SESSION_PROMPT.md)

---

## 1. Fixed decisions and development authority

The following decisions are settled. Do not reopen them during implementation unless a verified source change makes the design impossible or unsafe.

- Binance is the live/demo account authority. Never seed, reset, size, or display an authoritative wallet from a hard-coded `400`, `5000`, or any other configured starting amount.
- A process or container restart resumes the active accounting epoch. Only an explicit, authorized accounting reset creates a new epoch, and Phase 1 does not implement or invoke that reset.
- Futures and Spot are different pools and accounting domains.
- Realized account economics are epoch-filtered Binance income events. Unrealized PnL comes from the fresh signed account observation. Current per-runner core portfolio rows remain diagnostics because they duplicate one shared account value under multiple strategy IDs.
- Strategy wallets compound realized economics only. Positive unrealized PnL never funds new entries; negative unrealized PnL reduces headroom. This becomes enforceable only in later phases.
- Raw exchange amounts retain full Decimal precision. Strategy postings eventually round to three decimal places; the exact residual remains in `HOUSE/ROUNDING` at full precision.
- The deployment-local risk day uses a persisted IANA timezone selected during setup. It is not fixed to UTC or `Asia/Dubai`. Timezone work is Phase 2, not Phase 1.
- Hedge Mode ownership is side-granular: `(pool, instrument, position_side)`. Opposite LONG and SHORT legs can have different owners; same-side sharing is prohibited. This is Phase 3/4 work.
- Every new or increasing live/demo order will eventually require an atomic central reservation. Existing exit and protective paths must remain available. This is Phase 4 work.
- Existing features are extended first. A similarly named object is not automatically suitable, but no duplicate subsystem may be introduced when the audited plan identifies a reusable one.

### Latest tested source lineage

| Repository/surface | Required base | Location |
|---|---|---|
| NT-V3 manager/core integration | `64fe936277b973b985843e74b0bf8a3ad88d4245` on `codex/universal-reconciliation-identity-repair-integration` | `/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration` |
| Strategies integration | `b0879799c264a592bfa0c3d18786173dfd56706f` on `codex/universal-reconciliation-identity-repair-routing-integration` | `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration` |
| Reviewed specification and plans | Documentation branch currently rooted through `fd91e24` plus this handoff commit | `/home/neelesh/NT-V3` |

Phase 1 changes only NT-V3. Do not modify the Strategies repository, its YAML, or any strategy entry/sizing source.

### Non-authorized operations

Completing this development session does **not** authorize:

- deployment to the demo or live fleet;
- a Binance/accounting reset;
- a container restart;
- a live-mode switch;
- a strategy allocation change;
- an `observe → display` production mode switch;
- any Phase 2–5 schema or behavior.

The developer may build disposable containers and databases and may run read-only tests. Any test using Binance must use mocks/fixtures unless the operator separately authorizes a signed read-only canary.

---

## 2. Five-phase delivery sequence

| Phase | Deliverable | Behavior changed | Independent stop point |
|---|---|---|---|
| 1 — next session | Signed Binance account/income observations, observation schema, coordinator, existing account headline cutover behind `ACCOUNTING_MODE` | Account headline display only after a separately authorized canary | Correct source/freshness/status are visible; strategies are untouched |
| 2 | Balanced append-only account journal, exact reconciliation, explicit reset, persisted local timezone | Account accounting lifecycle | Account and `HOUSE` tie exactly; restart and reset semantics are proven |
| 3 | Native strategy attribution, allocation snapshots, inventory lots, rolling wallet projection in shadow | Reporting only | Per-strategy contribution/wallet reconciles without changing entries |
| 4 | Atomic capital reservations and account-symbol mutation fencing | New/increasing entry authorization | Cross-runner oversubscription is impossible; exits remain available |
| 5 | Rolling-wallet sizing, local daily-risk calendar, reporting cutover | Dynamic compounding | All six strategies size from approved reconciled wallets |

The current session ends after Phase 1 code and evidence are ready for review. The full plan remains authoritative for Phases 2–5.

---

## 3. Reuse boundary for Phase 1

### Must reuse and extend

- `nui/sdk/venue_binance.py` for signed Binance credentials, transport, and endpoint behavior.
- `nui/sdk/dsn.py`, its generated mirrors, and `scripts/sync_dsn_resolver.sh` for DSN resolution.
- `nui/sdk/settings.py` for immutable configuration.
- Alembic and migration 58's owner/capability/login-role, fixed-search-path, revoke/grant, and credential-provisioning patterns.
- Existing `events(category='component_state')`, `nautilus_events` `COMPONENT_STATE`, SSE, `/api/v1/admin/health`, `/api/v1/component-health`, and `HEALTH_MONITOR_CONTAINERS`.
- Existing `GET /api/v1/account-state`, `GET /api/v1/reports/capital-summary`, NUI account/Portfolio surfaces, `NTStore`, `NTBus.apiFetch`, and Telegram account summary.
- Existing PG-backed manager fixture and identity-repair UI flows; generalize the fixture instead of creating an accounting-only harness.
- Existing React source and committed Babel output. Build with:

  ```bash
  npm --prefix nui/manager/static/v3 run build
  ```

### Hard do-not-create list

Phase 1 must not create:

- a second Binance signer, HTTP transport, credential reader, or Futures client;
- `ops/accounting-coordinator/binance_source.py`;
- a second DSN parser, settings loader, DB framework, event bus, notification bus, health endpoint, or account read endpoint;
- a new NUI account store, dashboard, polling framework, fetch wrapper, modal, or risk control;
- `accounting_settings`, `accounting_cash_movements`, `strategy_order_intents`, `strategy_position_claims`, `strategy_capital_accounts`, or `accounting_reset_operations`;
- `nui/sdk/strategy_accounting.py`, `strategies/shared/strategy_accounting.py`, or `tests/ui/accounting_fixture_server.py`;
- any Phase 2 journal/posting/reset table or any Phase 3/4 allocation/reservation table.

If a shared account read-model helper is necessary, first prove that manager and relay images can import one common module. It must accept an existing database connection and must not own a connection, DSN, signer, cache, or background loop.

---

## 4. Phase 1 execution plan

Every task follows red → green → focused regression → commit. Keep commits small and do not stage unrelated dirty files.

### Task 0 — Create an isolated, traceable implementation worktree

**Files changed:** none in the source worktrees; this task only creates the new worktree and imports reviewed documentation.

- [ ] Confirm the source worktree still resolves to `64fe936277b973b985843e74b0bf8a3ad88d4245`.
- [ ] Confirm the documentation checkout contains only the expected documentation changes relative to `fd91e24` before importing its current HEAD.
- [ ] Create `/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase1` on `codex/binance-accounting-phase1` from the exact tested NT-V3 commit.
- [ ] Cherry-pick the four reviewed design/audit documentation commits and the current documentation-only handoff commit. Stop if the current docs HEAD changes non-documentation files.
- [ ] Record `git rev-parse HEAD`, `git status --short`, the source commit, and the Strategies reference commit in the Phase 1 evidence file.
- [ ] Preserve the untracked `_forensics` and `test-results` content in the source worktree. Do not clean, move, or commit it.
- [ ] Run the existing focused identity-repair/terminal-latch tests before code changes and record the result.

Suggested setup commands are provided in the next-session prompt. Review their output before each mutating Git command.

### Task 1 — Establish one accounting release lane

**Files:**

- Create `tests/accounting/conftest.py`
- Create `tests/accounting/test_release_lane.py`
- Create `scripts/test-accounting-release.sh`
- Modify `.github/workflows/ci.yml`
- Modify `tests/ui/playwright.config.js`
- Create `docs/sys_docs/runbooks/accounting-release-evidence.md`

- [ ] Write a failing contract test proving the lane selects accounting tests without collecting unrelated migration/vendor trees.
- [ ] Run that test and record the expected failure.
- [ ] Implement `scripts/test-accounting-release.sh` with explicit phases for manager/SDK/schema, vendored core in the existing local-core runner build, and selected UI tests. Unknown phase names and any failed phase must return non-zero.
- [ ] Stamp each evidence artifact with NT-V3 commit, optional Strategies reference commit, UTC run time, command, result, and image revision when a container participates.
- [ ] Extend the existing Playwright config so both identity-repair and `accounting_*.spec.js` tests are discoverable. Do not drop or rename the identity-repair flows.
- [ ] Add CI source/schema assertions for the full hard do-not-create registry and imports of designated reusable modules.
- [ ] Add an `accounting-contract` CI job that invokes the same release-lane entry point.
- [ ] Run the lane contract tests to green and prove that a deliberately failing child command propagates failure.
- [ ] Commit only this task as `test: add accounting release lane`.

### Task 2 — Extend the signed Binance SDK with exact Decimal observations

**Files:**

- Modify `nui/sdk/venue_binance.py`
- Create `nui/sdk/accounting_types.py`
- Create `tests/accounting/test_binance_account_source.py`
- Create `tests/accounting/test_binance_income_source.py`

**Public contract:**

- `fetch_futures_account_observation(...)`
- `fetch_futures_income_events(...)`
- `fetch_spot_account_observation(...)`

Names may be adjusted only to match an established convention in `venue_binance.py`; keep one implementation and update this document if adjusted.

- [ ] First add fixture-driven failing tests for Futures USDT `walletBalance`, total margin balance, total unrealized profit, available balance, account/position mode, exchange event time, and fetch time.
- [ ] Add typed immutable observation/event models. All monetary fields are `Decimal` from JSON string parsing through return values; no authoritative field passes through `float`.
- [ ] Keep raw/source timestamps distinct from local fetch timestamps.
- [ ] Add fixture-driven failing tests for `/fapi/v1/income` pagination, overlap windows, income type, asset, symbol, venue `tranId`, event time, signed amount, raw payload hash, duplicate pages, partial pages, timeouts, and rate limits.
- [ ] Implement overlapping income reads that exhaust pagination and expose stable venue identity so the repository can deduplicate before advancing its watermark.
- [ ] Add Spot tests and implementation for USDT free/locked cash plus raw non-USDT free/locked inventory. Never price non-USDT assets into deployable cash.
- [ ] Keep the existing `fetch_account_summary` contract backward-compatible.
- [ ] Prove through source/import tests that no second signer, endpoint wrapper, credential resolver, or HTTP client was added.
- [ ] Run the two new test modules and affected SDK tests to green.
- [ ] Commit only this task as `feat: add decimal Binance accounting sources`.

### Task 3 — Add only the observation schema as Alembic revision 011

**Files:**

- Create `alembic/versions/011_accounting_observation.py`
- Create `tests/accounting/test_011_accounting_observation.py`
- Modify `scripts/role-separation-grants.sql` and its static/live grant tests
- Modify `tests/test_initdb_bootstrap_invariants.py` only if its post-baseline head assertion requires it

**New tables and responsibilities:**

| Table | Minimum responsibility |
|---|---|
| `accounting_pools` | Stable account/pool identity and venue/mode eligibility |
| `accounting_epochs` | One active epoch per pool; cutoff/baseline provenance, status, and source hash; no hard-coded wallet |
| `venue_account_snapshots` | Full-precision signed observations with source/fetch/revision/mode/freshness fields |
| `venue_account_events` | Raw economic events with stable venue identity and idempotency |
| `accounting_ingestion_watermarks` | Per-pool/source cursor, overlap boundary, and last successful fetch |

- [ ] Write the schema and grant tests first. Test pool separation, one active epoch per pool, immutable baseline/source fields, unique venue event identity, Decimal-compatible numerics, and reconstruction status.
- [ ] Prove there is no seed value of `400`, `5000`, or any fixed wallet. If the approved existing epoch is represented, it begins `2026-10-22 19:11:53 UTC` in `RECONSTRUCTING` and receives its baseline only from evidence.
- [ ] Reuse migration 58's no-login owner → no-login capability → login-role pattern. Use a dedicated coordinator login/DSN; manager and relay receive named reads only; strategy runners receive no raw-event mutation rights.
- [ ] Explicitly `REVOKE ALL` from `PUBLIC` and `strategy_user` for every new table and sequence before narrow grants because historical default privileges are broad.
- [ ] Use fixed `search_path` and revoke `PUBLIC` execution on every security-definer function, if any is required in this revision.
- [ ] Prove privileges both statically and against `pg_catalog` in a live disposable fixture.
- [ ] Test upgrade and downgrade on an empty fixture. With populated append-only rows, downgrade must refuse with an actionable error or preserve the schema/data; it must never erase evidence.
- [ ] Do not edit frozen `postgres/init/*.sql` schema files.
- [ ] Run the migration/grant tests to green.
- [ ] Commit only this task as `feat: add accounting observation schema`.

### Task 4 — Add the read-only single-writer observation coordinator

**Files:**

- Create `ops/accounting-coordinator/Dockerfile`
- Create `ops/accounting-coordinator/requirements.txt`
- Create `ops/accounting-coordinator/main.py`
- Create `ops/accounting-coordinator/repository.py`
- Create `tests/accounting/test_observation_coordinator.py`
- Modify `nui/sdk/dsn.py` and its generated mirrors via `scripts/sync_dsn_resolver.sh`
- Modify `nui/sdk/settings.py` and `tests/test_sdk_settings.py`
- Modify `docker-compose.yml`, `.env.example`, `scripts/preflight.sh`, `scripts/setup-host-dirs.sh`, `scripts/init-secrets.sh`, `scripts/provision-db-credentials.sh`, and `scripts/role-separation-grants.sql`
- Modify existing admin/diagnostic health tests and Compose health-monitor assertions

- [ ] Write failing tests for PostgreSQL advisory-lock leader election, passive followers, deduplication before watermark advance, source/fetch/revision persistence, stale state, and recovery after restart.
- [ ] Use one documented stable 64-bit advisory-lock key derivation, consistent across processes and Python versions.
- [ ] Import and call the Task 2 functions directly. The coordinator owns no signer, credential parser, Binance endpoint wrapper, DSN parser, or calendar implementation.
- [ ] Target a five-second account poll. Fetch income with an overlap window, persist idempotently, then advance the watermark only after the transaction succeeds.
- [ ] Verify Futures Single-Asset Mode and a provable USDT asset row. Mark the pool ineligible/stale when either cannot be proven.
- [ ] Persist existing `events(category='component_state')` state and separately emit exactly one existing `nautilus_events` `COMPONENT_STATE` notification. The current component-state trigger does not notify; do not create or broaden a second bus and do not double-notify.
- [ ] Extend the existing `/api/v1/admin/health`, `/api/v1/component-health`, and `HEALTH_MONITOR_CONTAINERS`. Add no new health endpoint or panel.
- [ ] Extend the canonical DSN resolver with an `accounting` kind, sync existing mirrors, and prove drift tests pass. Provision a narrow coordinator secret/login through existing scripts while leaving authorization in the migration/grant workflow.
- [ ] Add `ACCOUNTING_MODE=off|observe|display` to immutable `Settings` with default `off`. Explicitly inject it into coordinator, manager, and relay services; `.env` interpolation by itself is not service injection.
- [ ] Add a Compose healthcheck. Coordinator failure must make accounting stale/unknown but must not stop manager or execution exits.
- [ ] Run focused coordinator, settings, DSN drift, health, and Compose tests to green.
- [ ] Commit only this task as `feat: add Binance accounting observation coordinator`.

### Task 5 — Replace only the existing account headline read path

**Files:**

- Modify `nui/manager/routers/diagnostics.py`
- Modify `nui/manager/routers/reports.py`
- Modify `nui/manager/static/v3/data/nt_data.js`
- Modify `nui/manager/static/v3/components/v3_app.jsx`
- Modify `nui/manager/static/v3/components/v3_ext.jsx`
- Rebuild `nui/manager/static/v3/dist/v3_app.js` and `v3_ext.js`
- Modify `ops/telegram-relay/queries.py` and `ops/telegram-relay/bot_handler.py`
- Create `tests/accounting/test_accounting_account_api.py`
- Create `tests/ui/accounting_headline_manager.spec.js`
- Rename/generalize `tests/ui/identity_repair_db_fixture_server.py` to `tests/ui/manager_db_fixture_server.py` and update identity-repair consumers

**Existing API contract to extend:**

`GET /api/v1/account-state` remains canonical and adds `pool`, `source`, `epoch`, `status`, `freshness/age`, wallet, margin, available, realized, unrealized, source event time, fetch time, and reconstruction state. `GET /api/v1/reports/capital-summary` remains the compatibility endpoint and marks Phase 1 strategy rows as non-authoritative.

- [ ] Write failing API tests for fresh, stale, reconstructing, missing, and invalid-account-mode states.
- [ ] Compute Futures headline realized only from active-epoch Binance income types `REALIZED_PNL`, `FUNDING_FEE`, and `COMMISSION`, retaining the exchange sign. Never obtain the headline by summing strategy/core snapshots.
- [ ] Use exactly one shared read-model implementation across manager and relay if their import/runtime topology supports it. Otherwise keep SQL ownership in the existing queries layer and add parity tests; do not duplicate arithmetic silently.
- [ ] Extend the existing account-state and capital-summary responses. Preserve current diagnostic data under an explicitly labelled legacy/diagnostic section.
- [ ] Label legacy per-strategy rows `legacy journal estimate — not account authority` until Phase 3.
- [ ] Extend the existing `NTStore`, `NTBus.apiFetch`, Portfolio/`AccountReport` components, and account summary. Do not create another store, fetch wrapper, poller, panel, or dialog.
- [ ] Replace truthiness fallback such as `canonicalValue || legacySum`; valid zero is zero. Missing/stale state must remain explicitly missing/stale and may show only a clearly labelled diagnostic comparison.
- [ ] Extend the Telegram account summary from the same stored read model and source/epoch/timestamps.
- [ ] Generalize the existing PG-backed manager fixture. It must apply Alembic to head and provision accounting roles before serving both accounting and identity-repair routes.
- [ ] Rebuild committed UI artifacts with `npm --prefix nui/manager/static/v3 run build` and run `tests/test_frontend_build.py`.
- [ ] Before UI verification, read `/home/neelesh/.codex/skills/ui-designer/assets/playwright-verification.md`. Capture before/after screenshots for clicks, after screenshots for other actions, and an error frame on failure under `tmp/screenshots/...`.
- [ ] Run fresh, stale, reconstructing, missing, and legitimate-zero Playwright flows. Rerun identity-repair Playwright flows to prove the shared fixture/config remains intact.
- [ ] Commit only this task as `feat: show Binance-authoritative account headline`.

### Task 6 — Integrate, document, and stop at the review gate

**Files:**

- Modify `docs/sys_docs/ARCHITECTURE.md`
- Modify `docs/USER_GUIDE.md`
- Modify `docs/TROUBLESHOOTING.md`
- Create `docs/sys_docs/runbooks/accounting-coordinator.md`
- Update the revision-labelled Phase 1 evidence under `docs/sys_docs/_forensics/accounting/phase1/` only if repository policy permits generated evidence in Git

- [ ] Document source authority, mode transitions, stale/reconstructing behavior, coordinator leader/follower behavior, required secrets/roles, rollback, and the fact that Phase 1 does not change strategy sizing.
- [ ] Run `./scripts/test-accounting-release.sh phase1` and retain its revision-labelled result.
- [ ] Run `python3 -m pytest -q tests/accounting -k 'account or income or observation'`.
- [ ] Run the existing identity-repair and terminal-latch regression command from Section 5.
- [ ] Run `npx playwright test --config tests/ui/playwright.config.js tests/ui/accounting_headline_manager.spec.js` from the repository root, plus the existing identity-repair UI specs.
- [ ] Run `npm --prefix nui/manager/static/v3 run build` again and prove the Git diff contains no unstaged generated drift.
- [ ] Run source/schema assertions proving all hard do-not-create names remain absent and no strategy source/YAML changed.
- [ ] Review `git diff --check`, `git status --short`, and the final diff. Confirm unrelated files were not staged.
- [ ] Commit documentation/evidence as `docs: document accounting observation phase`.
- [ ] Stop. Report test evidence, commits, remaining canary gates, and any pre-existing failures. Do not deploy or move production mode.

---

## 5. Required verification commands

Run from the Phase 1 NT-V3 worktree unless noted otherwise.

```bash
./scripts/test-accounting-release.sh phase1
python3 -m pytest -q tests/accounting -k 'account or income or observation'
python3 -m pytest -q tests/test_frontend_build.py tests/test_sdk_settings.py
npm --prefix nui/manager/static/v3 run build
npx playwright test --config tests/ui/playwright.config.js tests/ui/accounting_headline_manager.spec.js
```

Existing NT-V3 safety regression set:

```bash
python3 -m pytest -q \
  tests/test_identity_repair_executor.py \
  tests/test_identity_repair_manager_api.py \
  tests/test_identity_repair_manager_schema.py \
  tests/test_identity_repair_observation.py \
  tests/test_reconciliation_identity_repair_pg.py \
  tests/test_reconciliation_identity_repair_schema.py \
  tests/test_terminal_kill_latch_remediation.py \
  tests/test_terminal_kill_latch_schema.py \
  tests/test_terminal_latch_boot_guard.py \
  tests/test_terminal_latch_command_consumption.py \
  tests/test_terminal_latch_p0_atomicity.py \
  tests/test_terminal_latch_restart_hardening.py
```

Also run the identity-repair Playwright specs discovered by `tests/ui/playwright.config.js`. The accounting lane should invoke the vendored core tests in the runner image rather than attempting to collect unavailable compiled core extensions on the host.

### Phase 1 code-complete criteria

- Focused lane, SDK, migration, coordinator, manager/API, frontend build, Telegram, and Playwright tests pass.
- The new feature defaults to `off`.
- No strategy source, strategy YAML, reservation, sizing, allocation, reset, or compounding behavior changed.
- Existing account/health/event/UI surfaces were extended; no duplicate framework or route was added.
- Missing, stale, reconstructing, mode-invalid, and valid-zero states are explicit.
- The implementation is ready for operator-reviewed signed read-only canary and shadow soak, but neither is falsely reported as completed.

### Phase 1 deployment gate still requiring operator action

After code review—not in this development session—the release requires a signed read-only comparison, complete income pagination from the approved epoch cutoff, one full funding interval or 24-hour soak (whichever is longer), stable deduplication over restart, revision-labelled images, and explicit approval before `observe → display`.

---

## 6. Later-phase guardrails for future sessions

These items are not Phase 1 work, but must remain visible so Phase 1 does not create incompatible shortcuts.

- Phase 2 reuses the observation tables to create balanced journal events/postings, exact pool reconciliation, reset preview/execute, and one persisted IANA risk timezone. Financial mutations insert into the existing hash-chained `nui_audit_log` atomically; the fail-soft `_audit_v3` helper is supplemental only. Generic metadata writes must reject protected `accounting.*` keys.
- Phase 3 disables old all-history `pnl_carryover` in every non-off accounting mode, extends existing native order/claim evidence, and uses the existing `strategy_capital_pnl_summary(...)` and profit routes. It does not create another SDK or wallet endpoint.
- Phase 4 consumes/release reservations through shared fill lifecycle handlers, including every partial fill before the final-status gate. It extends core claim registry behavior to native side identity and fences every strategy and core Binance leverage/margin mutation path. It must not put the current aggregate-net-aware RiskEngine into `REDUCING` as an accounting workaround.
- Phase 5 preserves each strategy's approved sizing formula unless a separate operator decision changes it. S3/S4/S5/S8 currently use fixed `1/max_open_trades` fractions, S6 uses percentage weight, and S11 uses a fixed stake requiring an explicit migration policy. Do not silently convert them to remaining-slot sizing.
- Allocation percentages are the only remaining business input and are not required for Phase 1. Request them before Phase 3 display/Phase 4 enforcement, not during Phase 1 implementation.

---

## 7. End-of-session handoff format

The implementing session must leave a concise report containing:

1. worktree, branch, base commit, final commit list, and dirty-state summary;
2. files changed by task and confirmation that Strategies was untouched;
3. exact test commands and pass/fail counts, separating pre-existing failures;
4. schema/role changes and downgrade evidence;
5. UI screenshot paths and any visual drift;
6. do-not-create/reuse audit result;
7. unresolved blockers or source drift;
8. operator-only canary/deployment steps still pending.

Do not claim Phase 1 deployed, soaked, or production-approved merely because its code and local tests are complete.

---

## 8. Superseding Phase 3 Handoff — 2026-10-29

This section supersedes the next-session boundary in this document for current work. Sections 1–7 remain historical Phase 1 execution guidance. A later operator instruction authorized a limited demo-runtime rollout after Phase 3 development; it did not authorize an accounting reset, signed-read restart, strategy display, soak waiver, or Phase 4 enforcement.

### Current source authority

| Repository | Worktree and branch | Base | Review-checkpoint head |
|---|---|---|---|
| NT-V3 | `/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase3`, `codex/binance-accounting-phase3` | `9d123768111c7e866d8ceaece5cafc9eb0d3b51a` | `8888e595589339f49f5d7435b31ef87e0a489e59` |
| Nautilus_Strategies | `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase3`, `codex/binance-accounting-phase3` | `b3a17e754454557e6ffde727eb707569f4c59927` | `7de4d936a85420d04078cd6f6c29b3fb52da3048` |

Both source branches were pushed. The active runtime integration commit is NT-V3 `679d66614dc5a5475cbefa29fcedd4f892f5f3a3`; the Strategies source checkout resolves to `7de4d936a85420d04078cd6f6c29b3fb52da3048`.

### Phase 3 checkpoint result

Tasks 3.1–3.5 are implemented and reviewed:

1. revision 014 adds allocation/lot state, exact order evidence, exact-side/wildcard claim compatibility, grants, and core claim/parser support;
2. one typed capital policy and the six approved entry paths record fail-open shadow intents and compare the frozen allocation basis without changing submitted quantity;
3. exact fill/fee/realized/Spot-lot/funding evidence produces append-only zero-net reclassification while external or unprovable economics remain HOUSE;
4. the same-named wallet projection feeds the existing report, profit, NUI, and Telegram surfaces with fail-closed pool/epoch/display coverage;
5. future reset preview/execute binds versioned allocations and atomically creates strategy/HOUSE openings with rollback at every insertion boundary.

The Phase 3 migration is `014_extend_strategy_accounting` with `down_revision = "013_accounting_transfer_type"`. Production 013 was already occupied and was not rewritten. The NUI accounting bug fix uses `015_fix_nui_pnl_misattribution` without rewriting deployed revision 014. Future Phase 4 reservations must use revision 016.

The complete Phase 3 lane passed 734 tests with one expected skip at NT-V3 `2cdab790` and Strategies `7de4d936`. The exact release-wheel, runner-image, migration, UI screenshot, ordered commit, reuse, and test evidence is recorded in [the phased plan execution record](2026-10-25-binance-pnl-rolling-wallet-phased-implementation.md#10-phase-3-implementation-and-limited-runtime-rollout-record--2026-10-29).

### Verified limited deployment state

- Pre-change backup: `/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration/backups/nt_trading_2026-10-29T02-31-13Z.sql.gz`, 187 MiB, gzip verified, SHA-256 `2cd8128c60a0c627d3115e446dc0ec91ef6c8b6884058bf945ba14bc344acc3d`.
- Database head: 014. Phase 3 allocation/lot/`ENTRY_INTENT`/reclassification row counts: `0/0/0/0`. Epoch state: `RECONSTRUCTING`; `baseline_wallet` remains `NULL`.
- Manager: healthy on image `sha256:a0ab4e818341f21ccc22c877137eea0364bb5b87cda0ed3ea675f6a61920eda3`.
- Telegram relay: healthy on image `sha256:904caf1bae6e76aa4cc037359b83eecbe0f630f049317aaf195b30700f5f3504`.
- Manager API smoke: 8/8 passed.
- Phase 3 coordinator image `sha256:06f0bf8f74ab6dd9fb4964713a695c98f3503f5d3830a69282930daff76d298f` is staged, not deployed; the older coordinator remains active.
- Runners were not recreated. Existing S8 remains unhealthy. The source checkout alone is not proof that runner-loaded Phase 3 code is active.
- Modes remain Binance `demo`, `ACCOUNTING_MODE=observe`, `ACCOUNTING_LEDGER_MODE=shadow`, and `STRATEGY_ACCOUNTING_MODE=off`.

No signed Binance read, reset, allocation activation, position/order change, submitted-size change, display activation, reservation, or Phase 4 enforcement was performed.

### Next authorized checkpoint

Do not begin Phase 4 or claim Phase 3 release completion. The next work requires explicit operator authorization and all of the following:

1. allocation percentages for Futures S3/S4/S5/S6/S8 and Spot S11, with each pool total `<=100%` and the remainder in `HOUSE/RESERVE`;
2. coordinator/runner restart authorization covering signed read-only behavior and order-lifecycle risk;
3. at least 24 hours plus one funding event of shadow evidence;
4. a flat/orderless signed reset yielding an `ACTIVE`, reconciled epoch;
5. exact conservation and rebuild parity;
6. no unresolved same-side collision and no material `HOUSE/UNATTRIBUTED` balance;
7. a separate Phase 4 plan/review/deployment authorization.

---

## 9. Superseding NUI PnL Incident Handoff — 2026-10-30

This section supersedes the runtime observations in Section 8 for the immediate next session. It records a read-only investigation of the PnL currently shown by NUI. The investigation did not change code, containers, modes, orders, positions, allocations, accounting state, or Binance state and did not initiate a new signed Binance read.

### Incident verdict

The NUI legacy capital cards are materially wrong as per-strategy and account PnL. They do **not** prove that the Binance account was blown or liquidated.

At approximately `2026-10-30T05:45Z`, NUI displayed roughly:

- allocated equity: `2400 USDT`;
- realized PnL: `-1229.88 USDT`;
- unrealized PnL: `-349.93 USDT`;
- deployed notional: `1455 USDT`;
- allocated free: approximately `-635 USDT`;
- margin balance: unavailable because the authoritative signed account observation was stale.

The negative allocated-free headline is arithmetic over incompatible diagnostic inputs:

```text
2400 allocation - 1229.88 reported realized - 349.93 reported unrealized
- 1455 deployed notional ~= -635 allocated free
```

It is not a Binance wallet balance. The API explicitly labels the result `diagnostic_only` and `legacy journal estimate — not account authority`, with `STRATEGY_ACCOUNTING_MODE=off`.

### Decisive contradiction

The latest `nt_core_portfolio_snapshots` values summed exactly to the bad NUI headline:

```text
ui_source_realized   -1229.8797
ui_source_unrealized  -349.9316
```

The strongest impossible row was S4:

```text
strategy                    core realized  core unrealized  core exposure  closed  open
s4_ralli_v1_binance_nt          -496.0442           -7.5256       281.3318       0     0
```

S4 cannot have `-496.04` of strategy realized PnL while its own `live_trades` history contains zero closed trades. This alone invalidates the NUI headline as strategy PnL.

Independent sources disagreed materially:

- `nt_core_closed_position_ledger`: `358` rows totaling `-60.7103 USDT` across S3/S5/S8;
- `/api/v1/reports/portfolio-realized-pnl?range=All&period=day`: `-5.00404383 USDT`, with one unknown bucket;
- legacy NUI capital summary: approximately `-1229.88 USDT`;
- legacy coverage: `330/381` verified closed trades and `51` unknown, so no exact realized-total claim is currently justified.

Do not substitute `-60.7103` or `-5.0040` as the final authoritative answer. The correct conclusion is that the `-1229.88` headline is disproven and the exact strategy-realized total remains unresolved until the sources reconcile.

### Account-not-blown evidence and limitation

The environment remains Binance `demo`, not live funds. Current runner-published shared-account metadata around `2026-10-30T05:45Z` reported:

- Futures net capital approximately `4931.8–4932.5 USDT`;
- Futures available capital approximately `4782.7–4826.1 USDT`;
- Futures unrealized PnL approximately `-7.0–-7.4 USDT`;
- Spot total value approximately `10020.13 USDT`, including `5000 USDC` and other demo assets.

These runner values are corroborating metadata, not the accounting authority, and the Futures rows are repeated views of one shared account; never sum them across strategies. They provide strong evidence against an account blow-up, but they do not certify the exact current venue wallet.

The authoritative signed Futures observation was approximately 26 hours stale:

```text
wallet/margin/available  4999.92581093 USDT
fetched_at               2026-10-29T03:45:18.616Z
pool eligibility         STALE
reason                   income observation unavailable
epoch                    RECONSTRUCTING
baseline_wallet          NULL
display_authoritative    false
```

The old `nt-v3-accounting-coordinator` was exited with code `137` and was not OOM-killed. Before exit its logs repeatedly reported `income history invalid: conflicting rows shared an income identity`. A fresh signed read would be required to certify the present Binance balance. Do not restart the coordinator or runners without explicit signed-read and order-lifecycle authorization.

### Confirmed root cause

The Strategies bridge publishes whole process/reconciled portfolio aggregates under one actor strategy ID:

- `strategies/shared/nui_bridge_actor.py::_publish_core_portfolio_snapshot()` calls `portfolio.realized_pnls()`, `unrealized_pnls()`, `total_pnls()`, and `net_exposures()`;
- it writes those values to `nt_core_portfolio_snapshots` with `strategy_id = self._strategy_id`;
- the reconciled portfolio can contain shared-account or external state and is not proof of an isolated strategy wallet.

The deployed `strategy_capital_pnl_summary(...)` in revision 014 then prefers that mislabeled snapshot over the strategy-owned `live_trades` projection:

```sql
COALESCE(core.realized_pnl, t.realized_pnl, 0)
COALESCE(core.unrealized_pnl, t.unrealized_pnl, 0)
```

NUI sums those rows, duplicating or misattributing account/process economics as strategy PnL. The S4 contradiction proves this is active, not hypothetical.

The currently modified `nui/sdk/pnl_carryover.py` is not the root cause. Runner metadata reported `accounting_carryover_source=none`, while the erroneous headline exactly matched the latest core portfolio snapshots.

### Current source and dirty-state boundary

At investigation time:

| Repository | Worktree | Branch | HEAD |
|---|---|---|---|
| NT-V3 runtime | `/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration` | `codex/universal-reconciliation-identity-repair-integration` | `a6c07458d96478906a03e8b7a667f3e54fb0dcb9` before this handoff commit |
| Strategies runtime | `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration` | `codex/universal-reconciliation-identity-repair-routing-integration` | `cf404b42d04101d4c67b7a1b71c612acc691a0d7` |

Both runtime worktrees contain unrelated operator/user changes. Preserve them exactly:

- NT-V3 modified: `nui/sdk/pnl_carryover.py`, `runner/Dockerfile`, `tests/test_sdk_pnl_carryover.py`;
- NT-V3 untracked: `tests/test_runner_runtime_dependencies.py`, historical `_forensics`, and `test-results/`;
- Strategies modified: `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py`;
- Strategies untracked: `tests/test_s11_nui_sdk_import.py`.

Do not clean, reset, overwrite, stage, or fold those paths into the PnL fix. Create clean isolated fix worktrees from the recorded committed heads after rechecking for source drift.

### Evidence and reproducibility

Live UI evidence is retained outside the repositories:

- `/home/neelesh/tmp/screenshots/LiveNuiPnlInvestigation/current_portfolio_pnl/008_before_click_logs.png` — current legacy PnL cards;
- `/home/neelesh/tmp/screenshots/LiveNuiPnlInvestigation/current_portfolio_pnl/009_after_click_logs.png` — Logs & Reports;
- `/home/neelesh/tmp/screenshots/LiveNuiPnlInvestigation/current_portfolio_pnl/010_before_click_account.png`;
- `/home/neelesh/tmp/screenshots/LiveNuiPnlInvestigation/current_portfolio_pnl/011_after_click_account.png` — stale authoritative account panel;
- `/home/neelesh/tmp/screenshots/LiveNuiPnlInvestigation/current_portfolio_pnl/012_after_account_text_capture.png`;
- `/home/neelesh/tmp/screenshots/LiveNuiPnlInvestigation/current_portfolio_pnl/live_api_payloads.json` — authenticated local manager payloads captured during the investigation.

The screenshot chain includes error frames `002`, `004`, and `005` for failed setup attempts, as required by the UI verification protocol. No reference-image visual comparison applies to this live operational diagnosis.

Read-only database reproduction:

```bash
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
  -v ON_ERROR_STOP=1 -P pager=off -c "
WITH latest AS (
  SELECT DISTINCT ON (strategy_id)
         strategy_id, realized_pnl, unrealized_pnl, net_exposure, ts_calculated
    FROM nt_core_portfolio_snapshots
   WHERE currency='USDT'
   ORDER BY strategy_id, ts_calculated DESC
), trade AS (
  SELECT strategy_id,
         count(*) FILTER (WHERE status<>'open') AS closed_count,
         count(*) FILTER (WHERE status='open') AS open_count
    FROM live_trades GROUP BY strategy_id
)
SELECT l.strategy_id, l.realized_pnl, l.unrealized_pnl, l.net_exposure,
       COALESCE(t.closed_count,0), COALESCE(t.open_count,0)
  FROM latest l LEFT JOIN trade t USING(strategy_id)
 ORDER BY l.strategy_id;"
```

### Required next-session workflow

Treat this as a cross-repository accounting defect. Use the development governor, isolated worktrees, TDD, sequential spec/quality review, and verification-before-completion.

1. **Reconfirm without mutation.** Recheck both runtime HEAD/status values, modes, container/image state, the S4 contradiction, and the stale coordinator boundary. Stop on unexplained source drift.
2. **Create isolated fix worktrees.** Suggested branches are `codex/fix-nui-pnl-misattribution` in NT-V3 and Strategies, based on the committed heads above. Do not use the dirty runtime worktrees for implementation.
3. **Capture focused RED tests before production changes.** At minimum prove:
   - a strategy with zero strategy-owned closed/open trades cannot receive nonzero strategy PnL or exposure from a shared core snapshot;
   - two runners observing one shared account cannot cause the account PnL to be summed twice as strategy PnL;
   - legacy/off-mode summary uses only strategy-owned, coverage-aware evidence;
   - unknown closed PnL remains unknown rather than silently zero or core-substituted;
   - account truth stays separate from allocation/strategy truth;
   - no report-only change can affect entry, quantity, claims, reservations, orders, or positions.
4. **Fix provenance at the producer and consumer boundaries.** Do not merely hide the bad total in React. Stop publishing unscoped `Portfolio` aggregates as per-strategy authority, and make `strategy_capital_pnl_summary(...)` fail closed or use strategy-owned evidence when a core snapshot is not provably strategy-scoped.
5. **Do not rewrite deployed revision 014.** If the PostgreSQL projection/function definition must change, create revision 015 as an accounting bug-fix migration with downgrade coverage. Update the prior documentation statement so future Phase 4 reservations start at revision 016.
6. **Keep the existing surfaces.** Reuse `strategy_capital_pnl_summary(...)`, `/reports/capital-summary`, the existing NUI store/panel, profit routes, and Telegram queries. Do not create another PnL endpoint, client store, ledger, or ownership lookup.
7. **Add consistency diagnostics.** A nonzero core realized value with zero strategy-owned closes, or nonzero core exposure with zero strategy-owned opens, must be unavailable/degraded rather than `status=ok`. Cross-source disagreement must be visible and must block authoritative display.
8. **Investigate coordinator conflict separately.** Reproduce `conflicting rows shared an income identity` with fixtures and local tests. Do not weaken exact income identity or deduplication to make the warning disappear. Restoring signed observation is a separate operational checkpoint after code review and explicit signed-read authorization.
9. **Run the full affected verification.** Include accounting projection/report/profit/Telegram tests, `tests/accounting -k 'strategy or attribution or funding or external_activity or wallet'`, frontend build/settings tests, the complete Phase 3 release lane, and mandatory Playwright before/after/error screenshots for both the Portfolio and Account flows.
10. **Stop at review-ready code.** Do not reset accounting, fabricate allocations/baselines, enable `STRATEGY_ACCOUNTING_MODE=display`, restart signed-read services, close orders/positions, deploy, or begin Phase 4 without separate operator authorization.

### Acceptance criteria

The issue is fixed only when all of the following are demonstrated:

- S4 no longer displays realized PnL or exposure that it cannot own;
- the legacy/off-mode headline is rebuilt from strategy-owned evidence with explicit unknown coverage and cannot sum shared account state per runner;
- the Account panel remains independently sourced and does not reuse strategy allocation totals;
- cross-source disagreement produces an unavailable/degraded diagnostic, never a plausible-looking authoritative number;
- Decimal precision and existing Phase 2/3 append-only accounting semantics remain intact;
- all six runners preserve submitted quantities and default-off behavior;
- no live reset, signed-read restart, trading mutation, or Phase 4 enforcement occurs during development;
- spec and quality reviews are clean and the final handoff records RED/GREEN commands, migration evidence if used, screenshots, commits, and remaining operator-only steps.
