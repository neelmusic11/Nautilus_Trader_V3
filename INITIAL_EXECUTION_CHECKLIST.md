# Initial Execution Checklist

## Startup Gate

- [x] Hard-gate critical-risk classification recorded.
- [x] Clean Phase 2 worktree created from exact synchronized commit `56e44336c6a9553c887bc27ec0135c19ad4b98ec`.
- [x] Phase 1/deployment local and remote refs verified at the same commit before mutation.
- [x] Protected untracked source-worktree files recorded and preserved.
- [x] Strategies reference-only commit recorded; no Strategies edits authorized.
- [x] Audited Phase 2 design and phased implementation sections read.
- [x] TDD, small commits, sequential review, and verification-before-completion workflow recorded.

## Scope and Safety

- [x] `ACCOUNTING_LEDGER_MODE=shadow|active` recorded with initial/default `shadow`.
- [x] Four ordered Phase 2 tasks recorded.
- [x] Binance authority, exact Decimal, separate pool/asset domains, append-only balance, and compensation rules recorded.
- [x] Reset preview/execute and same-epoch restart boundaries recorded.
- [x] Phase 3–5 attribution, allocation, reservation, sizing, and risk-decision cutover excluded.
- [x] Signed reads, real reset, Phase 2 deployment, and ledger activation remain separately operator-gated.
- [x] Operator soak waiver recorded without weakening tests or reset/signed-read authorization.

## Baseline

- [x] Final Phase 1 release lane passed: `264`; `2` (`44 deselected`); `309` (`1 documented deselection`); `84`; `194`; Playwright `19`.
- [x] Immediate deployed-manager smoke recorded as `8 passed, 0 failed`.
- [x] Existing full security-audit false positive separated from Phase 2 work.
- [x] Phase 2 startup documents pass `git diff --check` and are limited to the Task 0 lineage record.

## Ordered Execution

- [ ] Task 2.1 begins with failing revision-012 schema/security contracts.
- [ ] Task 2.2 begins with failing ledger/source/reconciliation contracts.
- [ ] Task 2.3 begins with failing reset/restart/API/UI contracts.
- [ ] Task 2.4 begins with failing risk-calendar and protected-metadata contracts.
- [ ] Every task receives spec review followed by quality review before the next task.
- [ ] `./scripts/test-accounting-release.sh phase2` and all required focused/UI/rebuild gates pass before any completion claim.
- [ ] Final Phase 2 diff proves no Strategies source/YAML change and no prohibited registry/seam duplication.

## Immediate Next Step

- [ ] Commit Task 0, then write the first failing Task 2.1 test.
