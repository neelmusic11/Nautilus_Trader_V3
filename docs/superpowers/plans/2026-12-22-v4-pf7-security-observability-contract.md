# V4 PF7.2/PF7.3 Security and Observability Contract Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add fixture-backed, pure static/non-live contract seams for PF7.2 server-side security/RBAC and PF7.3 health/alert truth without activating routes, persistence, credentials, process control, or venue behavior.

**Architecture:** A single stdlib-only module accepts already-observed authorization, health, and alert evidence and returns fail-closed immutable contract records. It does not authenticate, open a database, call a transport, control a process, dispatch a command, calculate accounting, or perform auto-remediation. One machine-readable fixture and one focused test file cover both task families; the specification carries the normative contract and the existing governance lane selects the focused test.

**Tech Stack:** Python standard library, pytest, JSON fixtures, Markdown contract evidence, existing shell CI and SHA-256 fleet lock.

---

## Chunk 1: Freeze scope and exact paths

**Files:**

- Create: `docs/superpowers/plans/2026-12-22-v4-pf7-security-observability-contract.md`
- Create: `docs/superpowers/specs/2026-12-22-v4-pf7-security-observability-contract.md`
- Create: `nui/sdk/operational_controls_contract.py`
- Create: `tests/v4/test_pf7_operational_controls_contract.py`
- Create: `tests/v4/fixtures/pf7_operational_controls_cases.json`
- Modify: `.github/workflows/ci.yml` only to select the focused PF7.2/PF7.3 test in the existing non-live governance lane
- Modify: `README.md` only for canonical links to this specification and plan
- Modify: `config/v4/fleet.lock.yaml` only for exact hashes of the frozen task paths
- Modify: `AGENT_MEMORY.md`, `SESSION_MEMORY.md`, `CHANGELOG.md`, and `docs/NT_V4_V3_MODERNISATION_PLAN.md` only for coordinator status, evidence, and authority records

- [x] Confirm the current branch is clean at the accepted PF7.1 receipt and that PF7.2/PF7.3 are explicitly approved as bounded static/non-live work.
- [x] Confirm existing PF1.3 RBAC/health/alert JSON is design evidence only and that no PF7.2/PF7.3 pure implementation module exists.
- [x] Keep all existing `nui/manager/auth.py`, `nui/manager/routers/auth.py`, health monitors, alert handlers, database code, and route registration unchanged.

## Chunk 2: Write the failing fixture-driven tests

**Files:**

- Create: `tests/v4/fixtures/pf7_operational_controls_cases.json`
- Create: `tests/v4/test_pf7_operational_controls_contract.py`

- [x] Define fixture schema `nt-v4-pf7-operational-controls-cases/v1` with `task`, `status=offline_fixture_only`, security cases, health cases, and alert cases.
- [x] Cover PF7.2 security cases: distinct principal/scope, server-side policy evaluation, HttpOnly/TLS/CSRF/reauthentication, two-person approval, immutable container target, arbitrary-name denial, minimized proxy verbs, no JS-visible token, durable recovery-operation identity, and manager-restart uncertainty.
- [x] Cover PF7.3 cases: distinct liveness/readiness/trading-readiness, complete service/strategy inventory, command/recovery/accounting/market-data freshness, backup/disk/rate/authority dimensions, delivery/acknowledgement/escalation, delivery failure blocking activation, and no unsafe auto-remediation.
- [x] Assert identity binding, typed deny reasons, fail-closed unknown states, `venue_mutation=false`, and `auto_remediation=false` for every case.
- [x] Assert the pure module has no imports or calls for FastAPI, database clients, network transports, subprocesses, Docker, credentials, or venue dispatch.

Run the RED gate before creating the module:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
python3 -m pytest -q -p no:cacheprovider \
tests/v4/test_pf7_operational_controls_contract.py
```

Expected result: collection or import failures because `nui/sdk/operational_controls_contract.py` does not yet exist. Record the exact failure count and confirm it is caused by the missing implementation, not a test defect.

## Chunk 3: Implement the smallest pure contract seam

**File:** `nui/sdk/operational_controls_contract.py`

- [x] Add constants for the PF7.2 and PF7.3 contract IDs, schema version, allowed actions, deny reasons, probe states, freshness states, and alert outcomes.
- [x] Implement `evaluate_authorization(...)` to require server-side policy evaluation, exact principal/scope/target binding, secure HttpOnly session proof, CSRF proof, recent reauthentication for sensitive actions, distinct two-person approvals where required, deny arbitrary-name targets, allow only declared proxy verbs, and reject JS-visible tokens. It returns a copied decision record and never authenticates or authorizes a live request.
- [x] Implement `build_health_snapshot(...)` to require complete declared/observed inventories, preserve separate probe results, require all freshness and operational dimensions, reject unknown-as-fresh, and return trading readiness as denied whenever evidence is incomplete, stale, unknown, or failed. It never starts, stops, resumes, or repairs anything.
- [x] Implement `build_alert_receipt(...)` to require durable alert identity, delivery attempts/results, acknowledgement state/deadline, escalation evidence, and explicit activation blocking on required delivery failure. It never sends, acknowledges, escalates, or remediates an alert.
- [x] Deep-copy accepted mappings, reject duplicate/ambiguous identities and malformed states, and avoid all external-I/O imports.

Run focused GREEN:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
python3 -m pytest -q -p no:cacheprovider \
tests/v4/test_pf7_operational_controls_contract.py
```

Expected result: all focused cases pass with no runtime side effects.

## Chunk 4: Publish the normative specification and governance bindings

**Files:**

- `docs/superpowers/specs/2026-12-22-v4-pf7-security-observability-contract.md`
- `.github/workflows/ci.yml`
- `README.md`
- `config/v4/fleet.lock.yaml`
- `docs/NT_V4_V3_MODERNISATION_PLAN.md`
- `AGENT_MEMORY.md`
- `SESSION_MEMORY.md`
- `CHANGELOG.md`

- [x] Put exactly one machine-readable JSON contract block in the specification, binding PF7.2/PF7.3 requirements, cases, deny outcomes, and non-mutating guarantees to the fixture and implementation.
- [x] Add only the focused test variable and conditional governance selection to the existing CI lane.
- [x] Add canonical README links and repin exact SHA-256 hashes after all task bytes are frozen.
- [x] Add a new canonical-plan amendment recording the explicit approval, exact paths, static-only status, and prohibited effects. Do not mark runtime, release, or deployment gates satisfied.
- [x] Reconcile durable memory and session handover with exact commands, review state, hashes, receipts, and actions not performed.

## Chunk 5: Review, regression, and acceptance

- [x] Run focused tests, JSON/spec parsing, Ruff, format, compilation, conflict-marker scan, secret-shaped scan, and `git diff --check`.
- [x] Run the bounded PF1.1–PF7.3 governance/source-lock regression and then the full `tests/v4` suite.
- [x] Obtain an independent read-only adversarial review of the frozen implementation, fixture, specification, CI selector, and coordinator records. Convert findings to RED tests before correction. Delegated review capacity was unavailable; the coordinator's independent frozen-tree audit found no blocker.
- [x] Re-run all affected tests after the final correction and before byte freeze.
- [x] Stage only the exact owned paths and inspect cached name-status, stat, check, and full diff.
- [x] Create one bounded implementation commit, push explicitly, and accept only exact-head push and pull-request CI with every required job terminal-success.
- [x] Record the final receipt and stop before PF8, runtime activation, database/DDL, credentials, venue, Docker, release, deployment, strategy qualification, or cutover work.

## Verification commands

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
python3 -m pytest -q -p no:cacheprovider \
tests/v4/test_pf7_operational_controls_contract.py \
tests/v4/test_pf7_api_contract.py \
tests/v4/test_source_lock.py \
tests/v4/test_plan_traceability.py \
tests/test_i_installer_and_docs.py::test_every_committed_doc_referenced_in_readme

PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
python3 -m pytest -q -p no:cacheprovider tests/v4

ruff check nui/sdk/operational_controls_contract.py \
  tests/v4/test_pf7_operational_controls_contract.py
ruff format --check nui/sdk/operational_controls_contract.py \
  tests/v4/test_pf7_operational_controls_contract.py
python3 -m py_compile nui/sdk/operational_controls_contract.py \
  tests/v4/test_pf7_operational_controls_contract.py
git diff --check
```

## Safety and rollback

This batch is additive and offline-only. Rollback is limited to the new module,
fixture, test, specification, plan, governance selector, README link, fleet-lock
entries, and coordinator records. No runtime state exists to restore. A failed
security or readiness contract leaves all mutating controls disabled and does
not authorize a compensating process, database, credential, venue, deployment,
release, or cutover action.
