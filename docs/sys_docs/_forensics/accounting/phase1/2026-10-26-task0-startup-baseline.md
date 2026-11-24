# Phase 1 Task 0 — Startup Lineage and Baseline

- Recorded at: `2026-10-26T18:49:10Z`
- Worktree: `/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase1`
- Branch: `codex/binance-accounting-phase1`
- Exact tested base: `64fe936277b973b985843e74b0bf8a3ad88d4245`
- Pre-Task-0 HEAD: `40ca13e55ed5480e9596b73b1c82abcade94b5ba`
- Strategies reference only: `b0879799c264a592bfa0c3d18786173dfd56706f` (clean; not modified)

## Lineage and State

The isolated implementation worktree was clean before Task 0: `git status --short` produced no output. The exact tested base was followed only by these five reviewed documentation commits:

1. `0eb0875081e3ac6ac804c050c4cdd3ea151b8d25`
2. `5f1b5d2dde17400d7d1af90597ed03c2062781a6`
3. `5d24fb4fe0cd82c76586e75fa33c250ce1e23f42`
4. `34280de7343d1ca74f2cbea60046a91d23411ef4`
5. `40ca13e55ed5480e9596b73b1c82abcade94b5ba`

`git diff --name-only 64fe936277b973b985843e74b0bf8a3ad88d4245..40ca13e55ed5480e9596b73b1c82abcade94b5ba` listed only:

- `docs/superpowers/plans/2026-10-25-binance-pnl-rolling-wallet-phased-implementation.md`
- `docs/superpowers/plans/2026-10-26-binance-pnl-rolling-wallet-development-handoff.md`
- `docs/superpowers/specs/2026-10-25-binance-pnl-rolling-virtual-wallet-design.md`
- `docs/superpowers/startup/binance-pnl-rolling-wallet/NEXT_SESSION_PROMPT.md`

The source worktree's untracked content was not staged or committed by Task 0. A fresh `git -C /home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration status --short` returned exactly:

```text
?? docs/sys_docs/_forensics/2026-10-11/
?? test-results/
```

Repository policy permits this evidence location: `_forensics` is tracked and is excluded from the root README cross-reference gate.

## Baseline Command and Outcome

The full existing safety command was:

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

Exact recorded result: **309 passed, 1 failed in 143.35s**.

The only failure was:

```text
tests/test_terminal_kill_latch_schema.py::test_init_count_is_updated_for_the_new_latched_schema_file
```

`tests/test_terminal_kill_latch_schema.py` asserts that `tests/test_init_file_count.py` contains the literal `EXPECTED_COUNT = 56`. The exact-base count gate correctly contains `EXPECTED_COUNT = 57` after migration 58. This is a **pre-existing static assertion mismatch**, not a runtime terminal-latch failure. Task 0 does not fix or alter the failing test.

## Exact-Base Confirmation

```bash
git diff --exit-code \
  64fe936277b973b985843e74b0bf8a3ad88d4245 -- \
  tests/test_terminal_kill_latch_schema.py \
  tests/test_init_file_count.py
```

Result: exit code `0`, with no diff. Current and exact-base SHA-256 values also matched:

```text
7856b92433646928feb58c517c37bf521531afae0a1c0d1c0ed6308f188518ed  tests/test_terminal_kill_latch_schema.py
795d9862395c3f7b5a5f2c715f094012413e0cfc5b08120c4642b2889238b0fb  tests/test_init_file_count.py
```

## Safety Boundary

Task 0 authorizes documentation only. Phase 1 authorizes local code/tests behind `ACCOUNTING_MODE=off|observe|display`, default `off`, but does not authorize deployment, signed Binance reads, reset, restart, live/production mode changes, allocation changes, strategy source/YAML changes, or any Phase 2–5 behavior. Signed read-only canary, funding-interval/24-hour soak, restart/deduplication proof, and production transition remain operator-only gates.
