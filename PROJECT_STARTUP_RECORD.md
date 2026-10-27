# Project Startup Record

## Project

- Name: NT-V3 Binance accounting Phase 2 — append-only ledger, exact reconciliation, and reset lifecycle
- Date: 2026-10-28
- Requested by: Operator
- Worktree: `/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase2`
- Branch: `codex/binance-accounting-phase2`

## Startup Decision

- Gate mode: hard-gate
- Project type: high-risk financial ledger, reconciliation, reset-control, and timezone feature
- Risk level: critical
- Repo state: isolated and clean at the synchronized, deployed Phase 1 commit
- Selected workflow: execute the audited phased plan in order with test-driven development, one small task commit, spec review, quality review, and verification before completion
- Implementation allowed: local Phase 2 code, tests, and documentation. Phase 2 deployment, signed Binance reads, and a real reset are not authorized by the instruction to proceed with development.

## Lineage

- Phase 2 base: `56e44336c6a9553c887bc27ec0135c19ad4b98ec`
- Phase 1 and deployment branches were both local/remote synchronized to that exact commit before this worktree was created.
- Phase 1 was deployed with `ACCOUNTING_MODE=off`; signed observation remained disabled and the five accounting observation tables were empty at the post-deployment check.
- Source worktree untracked `docs/sys_docs/_forensics/2026-10-11/` and `test-results/` remain protected and out of scope.
- Strategies reference only: `b0879799c264a592bfa0c3d18786173dfd56706f`; no Strategies source or YAML change is authorized.

## Scope Snapshot

- Release objective: convert immutable venue observations into a balanced account/HOUSE book, add exact reconciliation and explicit Binance-derived reset control, and persist the deployment-local IANA risk calendar.
- Feature mode: `ACCOUNTING_LEDGER_MODE=shadow|active`, default and initial mode `shadow`.
- Ordered tasks:
  1. Alembic revision 012 with only journal, postings, reconciliation/control runs, daily baselines, protected accounting metadata, and least-privilege functions/grants.
  2. Exact-Decimal Futures, Spot, cash-flow, HOUSE, compensation, projection-rebuild, and reconciliation rules.
  3. Authenticated reset preview/execute and reconciliation APIs, same-epoch restart behavior, and reuse of existing UI/auth/transport seams.
  4. One persisted IANA risk timezone and shared DST-correct calendar boundary.
- Strategy attribution, allocations, rolling wallets, reservations, sizing, order admission, and decision-path calendar cutover remain Phase 3–5 work and are out of scope.

## Data-System Boundary

- Binance remains account authority. Raw observations and venue events retain full source precision with `Decimal` end to end.
- Futures and Spot remain separate pool/currency/asset domains; Spot inventory is never netted into Futures collateral.
- Every journal event is immutable and balanced. Corrections compensate rather than mutate. Idempotency is anchored to immutable venue-source identity.
- Reconciliation blocks on unexplained differences `>= 0.001 USDT`; successful Phase 2 development does not itself authorize live entry or a reset.
- Reset preview is evidence only. Execute requires authenticated local recovery-admin controls, a single-use immutable preview, final signed flat/orderless proof, and atomic audit/control/activation behavior.
- Normal restart reacquires the leader lock and resumes the same epoch; it never creates an epoch.

## Baseline and Deployment State

- Final post-hotfix Phase 1 release lane passed against `56e44336c6a9553c887bc27ec0135c19ad4b98ec`: manager/SDK/schema `264 passed`; reuse `2 passed, 44 deselected`; identity/terminal safety `309 passed, 1 intentional documented deselection`; Strategies safety `84 passed`; vendored core `194 passed`; Playwright `19 passed`. Evidence: `/tmp/ntv3-phase1-postdeploy-evidence/phase1/2026-10-27T20-33-29Z-56e44336c6a9.md`.
- Immediate post-deployment smoke passed `8/8` on the configured manager port.
- Full security audit reported `15 pass, 4 warn, 1 known pre-existing false-positive fail` because the unchanged audit script recognizes only one of two intentional Docker socket proxies.
- The operator explicitly waived soak. That does not waive focused tests, exact reconciliation, UI screenshot-chain verification, or any separate signed-read/reset authorization.

## Operator-Only Gates

- Signed Binance reads, including reset preview sources, require separate explicit approval; development uses mocks/fixtures.
- A real demo or production reset requires separate explicit approval while flat/orderless.
- Phase 2 deployment or `ACCOUNTING_LEDGER_MODE=active` requires a later explicit deployment decision after review-ready evidence.
- No Phase 2 work may restart running strategies, change allocation/sizing/orders, or alter Binance margin/leverage.

## Immediate Next Step

- Complete Task 0 baseline evidence and commit this startup record, then begin Task 2.1 with a failing revision-012 contract test.
