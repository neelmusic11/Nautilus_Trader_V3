# Next Session Development Prompt

Copy the complete prompt below into the next Codex session.

```text
Implement Phase 1 of the audited NT-V3 Binance PnL and rolling-wallet design. Work through the detailed execution handoff in order and stop after the Phase 1 review checkpoint. Do not deploy anything.

First read and obey the applicable AGENTS.md files. Then use these skills before implementation:
- development-governor
- using-git-worktrees
- test-driven-development
- subagent-driven-development if subagents are available, otherwise executing-plans
- verification-before-completion before making any completion claim

For UI work, also read and follow:
/home/neelesh/.codex/skills/ui-designer/assets/playwright-verification.md
The screenshot chain is mandatory: before and after each click, after other actions, and an error frame on failure.

Authoritative documents:
- /home/neelesh/NT-V3/docs/superpowers/specs/2026-10-25-binance-pnl-rolling-virtual-wallet-design.md
- /home/neelesh/NT-V3/docs/superpowers/plans/2026-10-25-binance-pnl-rolling-wallet-phased-implementation.md
- /home/neelesh/NT-V3/docs/superpowers/plans/2026-10-26-binance-pnl-rolling-wallet-development-handoff.md

Source authority:
- NT-V3 tested base: 64fe936277b973b985843e74b0bf8a3ad88d4245
- Existing source worktree: /home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration
- Create the implementation worktree at: /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase1
- Create branch: codex/binance-accounting-phase1
- Strategies reference only: b0879799c264a592bfa0c3d18786173dfd56706f at /home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration
- Do not modify the Strategies repository in Phase 1.

Before mutating Git state, run read-only checks and show the results. The intended setup is:

  git -C /home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration rev-parse HEAD
  git -C /home/neelesh/NT-V3 status --short
  docs_head="$(git -C /home/neelesh/NT-V3 rev-parse HEAD)"
  git -C /home/neelesh/NT-V3 diff --name-only fd91e24.."$docs_head"

The first command must equal 64fe936277b973b985843e74b0bf8a3ad88d4245. The documentation diff after fd91e24 must contain only the new execution handoff, startup prompt, and link update. If either check differs, stop and report the source drift instead of guessing.

Then create the clean worktree from the exact tested commit. Do not clean or alter the source worktree's untracked _forensics or test-results files:

  git -C /home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration worktree add -b codex/binance-accounting-phase1 /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase1 64fe936277b973b985843e74b0bf8a3ad88d4245
  git -C /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase1 cherry-pick 8945acc 213b23c 2ed8be7 fd91e24 "$docs_head"

Before cherry-picking, verify each commit is documentation-only. If the current documentation HEAD contains unrelated files, import only the three authoritative Markdown documents without taking unrelated changes and record what you did.

Objective for this session:
Complete Phase 1 — Binance account truth and display containment — behind ACCOUNTING_MODE=off|observe|display, default off. Deliver the focused test lane, exact Decimal Binance account/income sources, Alembic observation schema, least-privilege single-writer observation coordinator, and the existing account-state/NUI/Telegram headline integration. Use TDD and make one small commit per handoff task.

Execute these tasks exactly in order:
0. Create and record the clean lineage/worktree and run the baseline safety regressions.
1. Establish the dedicated accounting release lane and reuse/do-not-create assertions.
2. Extend nui/sdk/venue_binance.py with exact Decimal Futures account, income, and Spot observation methods; add no second signer or transport.
3. Add Alembic revision 011 with only accounting_pools, accounting_epochs, venue_account_snapshots, venue_account_events, and accounting_ingestion_watermarks; apply migration-58 role/security patterns and explicit revokes.
4. Add the single-writer read-only accounting coordinator using existing Binance, DSN, settings, event/SSE, health, Compose, and secret/provisioning systems.
5. Extend only the existing /api/v1/account-state, /api/v1/reports/capital-summary, NTStore/NTBus, Portfolio/AccountReport, and Telegram account summary. Generalize the existing PG-backed manager fixture and rebuild committed Babel output.
6. Run all integration/regression/UI verification, update documentation, review the diff, and stop at the review checkpoint.

Settled constraints:
- Binance is account authority; never hard-code 400, 5000, or any wallet amount.
- Restarts resume an epoch. Do not implement or invoke reset in Phase 1.
- Account realized is the active-epoch sum of signed REALIZED_PNL + FUNDING_FEE + COMMISSION income events. Unrealized comes from the fresh signed account observation.
- Never sum per-runner core portfolio rows for the account headline; retain them only as diagnostics.
- Use Decimal end to end for authoritative amounts; no float conversion.
- Missing, stale, reconstructing, invalid-mode, and valid-zero states must be explicit. Never use truthiness fallback to a legacy sum.
- Reuse existing APIs, stores, UI panels, health endpoints, event/SSE transport, DSN/settings, auth, and DB security patterns. Enforce the hard do-not-create registry in the handoff.
- No strategy source/YAML edits, allocation, rolling sizing, reservations, compounding, reset, local-timezone implementation, Binance margin/leverage mutation, or core risk-state changes in Phase 1.
- Do not ask design questions already resolved in the documents. Ask only if verified code/source drift creates a real safety or implementation blocker.

Safety/authorization boundary:
- No deployment, Binance reset, container restart, live-mode switch, allocation change, or production ACCOUNTING_MODE transition.
- Signed Binance reads require separate operator approval; use mocks/fixtures for development unless explicitly authorized.
- Preserve all unrelated dirty or untracked files and stage only Phase 1 files.

Required evidence before claiming code-complete:
- ./scripts/test-accounting-release.sh phase1
- python3 -m pytest -q tests/accounting -k 'account or income or observation'
- the full identity-repair and terminal-latch regression command in the handoff
- npm --prefix nui/manager/static/v3 run build
- python3 -m pytest -q tests/test_frontend_build.py tests/test_sdk_settings.py
- accounting and existing identity-repair Playwright flows using tests/ui/playwright.config.js and the mandatory screenshot chain
- git diff --check, final git status, reuse/do-not-create assertions, and proof no Strategies source/YAML changed

At the end, report:
- worktree/branch/base and final commits;
- files changed by task;
- exact test commands with pass/fail counts and clearly separated pre-existing failures;
- migration/role/downgrade evidence;
- UI screenshot paths and visual drift;
- reuse/do-not-create audit result;
- remaining operator-only canary, soak, and deployment gates.

Do not claim Phase 1 is deployed, soaked, or approved merely because local development passes. Stop after the review-ready Phase 1 handoff.
```
