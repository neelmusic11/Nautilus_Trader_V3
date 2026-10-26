# Project Startup Record

## Project

- Name: NT-V3 Binance PnL and rolling-wallet Phase 1 — account truth and display containment
- Date: 2026-10-26
- Requested by: Operator
- Worktree: `/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase1`
- Branch: `codex/binance-accounting-phase1`

## Startup Decision

- Gate mode: hard-gate
- Project type: high-risk trading/data-system feature with schema and display integration
- Risk level: critical
- Repo state: isolated and clean before Task 0; exact tested NT-V3 base plus five documentation-only imports
- Selected workflow: test-driven development with a fresh implementation subagent for each task and one small task commit at a time; each task then passes spec-compliance review first and code-quality review second, followed by verification-before-completion
- Implementation allowed: yes, for local Phase 1 code, tests, and documentation only after this startup record; no runtime or production mutation is authorized

## Lineage

- Exact tested NT-V3 base: `64fe936277b973b985843e74b0bf8a3ad88d4245`
- Imported documentation commits, in order:
  1. `0eb0875081e3ac6ac804c050c4cdd3ea151b8d25` — design Binance PnL and rolling wallets
  2. `5f1b5d2dde17400d7d1af90597ed03c2062781a6` — phased Binance accounting implementation plan
  3. `5d24fb4fe0cd82c76586e75fa33c250ce1e23f42` — capability-reuse audit
  4. `34280de7343d1ca74f2cbea60046a91d23411ef4` — reuse-audit gap closure
  5. `40ca13e55ed5480e9596b73b1c82abcade94b5ba` — development handoff and next-session prompt
- Pre-Task-0 HEAD: `40ca13e55ed5480e9596b73b1c82abcade94b5ba`
- Strategies reference only: `b0879799c264a592bfa0c3d18786173dfd56706f`; the Strategies repository is clean and must not be modified in Phase 1
- Dirty-state result: `git status --short` was empty in this implementation worktree before Task 0. The source worktree's untracked `docs/sys_docs/_forensics/2026-10-11` and `test-results` content remains out of scope and was not staged or committed by Task 0.

## Scope Snapshot

- Requested outcome: establish Binance-authoritative account observations and a contained account-headline cutover behind `ACCOUNTING_MODE=off|observe|display`, default `off`, without changing strategy behavior.
- Phase 1 in scope after Task 0: a focused accounting release lane; exact-Decimal Binance account/income sources; observation-only Alembic schema; least-privilege single-writer observation coordinator; and integration with existing account-state, NUI, Telegram, health, and event surfaces.
- Task 0 in scope: record lineage, startup controls, baseline result, data boundaries, and operator-only gates.
- Out of scope: deployment; signed Binance reads without separate operator approval; reset; restart; live or accounting mode transitions; strategy source/YAML, sizing, allocation, order, or execution changes; reservations; compounding; local-timezone implementation; margin/leverage mutation; core risk-state changes; and all Phase 2–5 behavior.

## Data-System Boundary

- Current supported cadence: Binance wallet/uPnL is connect-time plus on-demand and deployed per-runner account rows may be stale; Binance income is not ingested; manager open-order reconciliation is 300 seconds; strategy bridge snapshots arrive roughly every few minutes; NUI full fetch is about 30 seconds with uPnL SSE up to 1 Hz; daily boundaries are mixed UTC/hard-coded Dubai.
- Consumer-required cadence: Phase 1 account display target is at most 5 seconds old with explicit source age; the planned reservation freshness ceiling is configurable and initially 15 seconds; income ingestion must overlap after fills and poll periodically without missing settlement or funding events.
- Canonical data source: signed Binance live/demo account observations and Binance income events. Futures and Spot are separate accounting pools. Per-runner core portfolio rows are diagnostic only and are never account authority.
- Known boundary gaps: no durable Binance income ingestion, observation schema, cursor/watermark, or single-writer coordinator exists yet; deployed core account rows can be stale and duplicated across runners; source freshness and missing/reconstructing/invalid-mode/valid-zero states are not yet represented end to end.

## Baseline Safety Result

- The full identity-repair/terminal-latch command recorded `309 passed, 1 failed in 143.35s`.
- The sole failure was `tests/test_terminal_kill_latch_schema.py::test_init_count_is_updated_for_the_new_latched_schema_file`: it expects the literal `EXPECTED_COUNT = 56`, while exact-base `tests/test_init_file_count.py` correctly contains `EXPECTED_COUNT = 57` after migration 58.
- Classification: pre-existing static assertion mismatch; not a runtime terminal-latch failure, not introduced by the documentation imports, and intentionally not fixed in Task 0.
- `git diff --exit-code 64fe936277b973b985843e74b0bf8a3ad88d4245 -- tests/test_terminal_kill_latch_schema.py tests/test_init_file_count.py` returned zero, confirming both relevant files have no diff from the exact base.

## Operator-Only Gates and Known Gaps

- Signed read-only Binance comparison requires separate operator approval.
- Complete income pagination from the approved epoch cutoff, a full funding interval or 24-hour soak (whichever is longer), restart/deduplication evidence, and revision-labelled images remain pending.
- Deployment, any restart/reset, and any production `observe -> display` transition require explicit operator approval after code review.
- Strategy allocation percentages are a later-phase business input and are not required or requested in Phase 1.

## Immediate Next Step

- Next action: Task 1 establishes the dedicated accounting release lane using red -> green -> focused regression -> commit, without expanding Phase 1 scope.
- Owner: Phase 1 implementation controller and its sequential task/review agents
