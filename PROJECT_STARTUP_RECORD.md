# Project Startup Record

## Project

- Name: NT-V3 Binance accounting Phase 3 — strategy attribution and rolling wallets
- Date: 2026-10-28
- NT-V3 worktree/branch: `/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase3`, `codex/binance-accounting-phase3`
- Strategies worktree/branch: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase3`, `codex/binance-accounting-phase3`

## Startup Decision

- Gate mode: hard-gate
- Project type: critical feature plus migration
- Risk level: critical; attribution and wallet logic sits on a live-trading financial path
- Repo state: isolated NT-V3 worktree at the approved Phase 2 base, with protected untracked Phase 2 evidence and `test-results/`
- Selected workflow: Task 0, release-lane/default-off/reuse contracts, Tasks 3.1–3.5 in order, then final review and verification
- Implementation allowed: local code, tests, documentation, and review only. Display activation, signed Binance reads, reset, deployment, and every Phase 4 behavior are forbidden in this phase.

## Lineage

- NT-V3 base: `9d123768111c7e866d8ceaece5cafc9eb0d3b51a`.
- Strategies approved base: `b3a17e754454557e6ffde727eb707569f4c59927`.
- Strategies reviewed fixture-only baseline repair: `5cdb4bcbcc3a45ef9985df44a19b9701893f2aa0`.
- The generated Phase 2 evidence remains untracked and protected at `docs/sys_docs/_forensics/accounting/phase2/2026-10-28T14-19-56Z-9d123768111c.md`; neither it nor `test-results/` belongs in Phase 3 commits.

## Scope and Boundaries

- Feature mode: `STRATEGY_ACCOUNTING_MODE=off|shadow|display`, default `off`.
- Shadow mode is diagnostic: it never blocks an entry, changes quantity, acquires an authoritative claim, or mutates Binance.
- Phase 3 may accept nullable allocations. Display activation requires approved pool allocations totaling `<=100%`; missing allocations remain a release blocker, not an excuse to infer capital.
- Create Alembic migration 014 with `down_revision = "013_accounting_transfer_type"`. Never rewrite `013_accounting_transfer_event_type.py`.
- Extend existing order, claim, reporting, UI, transport, and configuration seams. Do not create parallel truth stores, ownership registries, order state machines, or wallet endpoints.
- The core-wheel baseline belongs in Task 3.1 and the final release verification, not Task 0.

## Data-System Boundary

- Current supported cadence: Phase 2 account-level journal, reconciliation, reset controls, calendar, and rebuild are implemented; Phase 3 per-strategy attribution and wallets are not.
- Consumer-required cadence: shadow every relevant entry/fill, attribute direct fees and signed-leg funding, and rebuild the same per-strategy wallet/contribution result from durable evidence.
- Canonical data source: Binance observations and immutable Phase 2 journal economics, correlated to exact strategy/order/fill/position-side identity. Unprovable economics remain `HOUSE/UNATTRIBUTED`.
- Known boundary gaps: the Phase 3 release lane is currently RED/unsupported; migration 014, intent/claim extensions, attribution, wallet surfaces, and atomic allocation-reset support remain unimplemented.

## Baselines

- `bash ./scripts/test-accounting-release.sh phase3` exits `2` with `unknown accounting release phase: phase3`; this is the required RED start.
- Phase 2 is green: schema `37`, ledger `56`, reset `22`, calendar `21`, rebuild/reconciliation `73`, reuse `2` (`48 deselected`), and UI `20` passed.
- The full identity/terminal command is intentionally RED at `309 passed, 1 failed`: the stale source assertion expects `EXPECTED_COUNT = 56`. Preserve the failure until its scoped update; do not skip or deselect it.
- Strategies began at `83 passed, 1 failed` from the stale S8 pause-guard fixture. The fixture-only repair is independently verified at `84 passed`, with spec and quality review clean.
- The prescribed UI protocol file path was absent at startup. The supplied mandatory screenshot rules and existing repository Playwright patterns remain authoritative for later UI work.

## Separate Release Gate

Release is not authorized by local completion. It additionally requires at least 24 hours plus one funding event in shadow, approved `<=100%` allocations, a flat/orderless final signed reset that atomically activates a reconciled epoch, exact conservation and rebuild, and no same-side claim collision or material unattributed economics.

## Immediate Next Step

Commit Task 0 startup records, then add the Phase 3 release-lane/default-off/reuse RED contracts before Task 3.1.
