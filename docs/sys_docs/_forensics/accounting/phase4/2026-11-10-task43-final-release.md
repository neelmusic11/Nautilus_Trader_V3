# Phase 4 Task 4.3 final release evidence

Date: 2026-11-10 (Asia/Dubai)

This is offline development and release evidence only. It does not authorize a signed Binance
read, database backup, reset, migration, image deployment, restart, mode change, order, cancel,
position closure, or canary activation.

## Audited source

- NT-V3 commit: `43e3a6647c419547605154b098c7421aafdcd772`
- NT-V3 Git tree: `f15b4f375b6634a6b27c796a9f9d6740886be41b`
- Clean release-context input tree SHA-256: `d888f1d14f35a33f5626c641f14a921beebec0ca8d6b2095d74c0b637e7efb01`
- Strategies commit: `3a034436884db407f62af83e54dc001cbe8908cd`
- Both repositories had zero tracked or staged changes at the final checkpoint. Previously
  collected forensic logs, screenshots, and `test-results/.last-run.json` remained untracked and
  were not deleted, staged, or used as release inputs.

## Canonical Phase 4 lane

Command:

```text
STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration \
  bash scripts/test-accounting-release.sh phase4
```

Fresh results:

- settings and release contracts: `117 passed`
- reuse/do-not-create contract: `1 passed`
- Task 4.2 + Task 4.3P revision-016/PostgreSQL/grant/recovery lane: `113 passed`
- Task 4.3 SDK lane: `143 passed`
- installed release-wheel Binance/core lane: `303 passed`
- Strategies default-off/six-runner lane: `69 passed`

Complete automatic log:

`docs/sys_docs/_forensics/accounting/phase4/2026-11-10T02-59-52Z-43e3a6647c41.md`

Log SHA-256: `f6ce984e2d03547ed83d6b8ebe98106c72eb296ed3b92e0fb05b9c4cc64c183d`

## Wheel, materials, and image provenance

- Wheel: `nautilus_trader-1.224.0-cp312-cp312-manylinux_2_36_x86_64.whl`
- Wheel bytes: `119532118`
- Wheel SHA-256: `65e71de8586b57a84496f82ffb4416699741c92ffab99cf1080048173c9908ea`
- Collected build-materials SHA-256: `c436c8df98263e20398346e6d1fd47ad786000ef574982a35bed6167a817258e`
- Image: `nt-v3-accounting-task43:43e3a6647c41`
- Immutable image digest: `sha256:3fde8b38587acdf829d971f838d0fc4a29812b79ac9c42a6caf15164462e0068`
- Image labels bind the exact commit, branch, clean input-tree SHA, materials SHA, wheel SHA,
  `release-wheel` core mode, and source `accounting-phase4-task43`.

Installed origin proof resolved config/common/Futures modules under
`/opt/ntv3-venv/lib/python3.12/site-packages/` and resolved
`nautilus_trader.execution.messages` to the compiled CPython `.so`. No `/work` source module
participated in the 303-test installed-wheel lane.

Pinned build inputs:

- `runner/release-build-materials.env`: `d927d1db429bffd2c4678ee202af02c1b85b9c21dcfac66ad1931bed8a0d70ad`
- `runner/requirements-ntcore-build.lock`: `7665be65696c360377b97df8299cd50102ee749ecefb573a054436c84f4877ab`
- `runner/requirements-runtime.lock`: `d5d172c3c015505b33303b3514c531f6aa4ff62b4bf18d819915142fb911f2bb`
- `runner/Dockerfile.ntcore-wheel`: `199696d5e6df62e7765cf76336176870002ebaa5ffa26af285585c0fd63cab64`
- `runner/Dockerfile`: `b23551af733257779769c4ce1e13ea8131fcebab38c140a92f3c3e917be48563`
- `scripts/build-nautilus-wheel.sh`: `52fbd6aa3f6fed1c36ac682f900c16b754f97bed8ba12d6b4148543a88a1a15f`

The hash-locked build closure contains Cython 3.2.4, NumPy 1.26.4, packaging 26.3, pip
26.3, poetry-core 2.3.1, setuptools 84.2.1, and wheel 0.48.0. The disposable pinned
builder passed `pip check`.

## Accounting and Task 8 boundaries

```text
python3 -m pytest -q tests/accounting/test_binance_account_source.py \
  tests/accounting/test_binance_income_source.py \
  tests/accounting/test_observation_coordinator.py
# 154 passed

python3 -m pytest -q tests/accounting/test_binance_income_identity_evidence.py \
  tests/accounting/test_binance_income_source.py \
  tests/accounting/test_observation_coordinator.py \
  tests/accounting/test_futures_ledger.py
# 228 passed
```

The Task 8 identity remains account namespace + `incomeType` + `tranId`; raw evidence hashes and
field-name-only diagnostics remain fail-closed. No captured conflict was normalized or split into
a different economics event.

## Full Phase 3 regression

The first invocation stopped before Playwright test execution because an explicit PATH selected
system Node 18. The source/UI contracts were already green. The corrected complete invocation used
the previously audited temporary Playwright 1.65 wrapper with Node 25.6.1 and reran the whole lane.

Fresh corrected results:

- settings: `21 passed`
- schema: `63 passed`
- SDK: `151 passed`
- attribution: `39 passed`
- wallet: `134 passed`
- reset: `49 passed`
- UI contract: `55 passed, 1 skipped`
- Playwright: `16 passed`
- installed compiled core: `433 passed`
- Strategies: `106 passed`

Corrected automatic log:

`docs/sys_docs/_forensics/accounting/phase3/2026-11-10T03-22-04Z-43e3a6647c41.md`

Log SHA-256: `dacfa8f526a905c3fb2d00503e1a70a30921eb0fe0cd8294977753324d0ab697`

The browser verification retained `89` PNG frames under
`tmp/screenshots/AccountingStrategyWallets/`. No UI source was changed by Task 4.3.

## Migration and immutable boundaries

- revision 015 SHA-256: `f0cbf7368ad78c803c0a116eeb28e142f42464aa92e309285d51f0a6485c3685`
- revision 016 SHA-256: `896e455c1dd0776cc68fb045105c5386a85fffe32ba0513b7f7430839f823367`
- role-grant replay SHA-256: `0f84444751ef8f3aa3c6683cfbbbd6b6447d6230106b79cfbcdb372f13914e34`
- frozen revision 014 Git blob: `b0435d02eaaa342c4d9f142be551a86600712fab`
- frozen init-55 Git blob: `6189002137c9a714b94a6194fdb2e3f0919f03b3`

The PostgreSQL lane covered 015→016, exact downgrade, and re-upgrade, including claim/lease
concurrency, expiry, recovery, grants, direct-DML denial, and generation fencing.

## Final static and manifest checks

- `tests/accounting/test_release_lane.py`: `80 passed`
- `scripts/test-accounting-release.sh --check-planned phase4`: exit `0`
- scoped `py_compile`: clean
- scoped Ruff: clean
- `bash -n` on both release scripts: clean
- worktree, index, and Task 4.3 range `git diff --check`: clean

## Explained stopped attempts

- `2026-11-10T02-46-56Z-7551b7d1cd75.md`: invocation inherited a real
  `STRATEGIES_COMMIT` into temporary fixture repositories; it stopped in release-contract tests
  before PostgreSQL, wheel, or image work.
- `2026-11-10T02-47-21Z-7551b7d1cd75.md`: the first canonical run proved settings/reuse,
  PostgreSQL, and SDK, then stopped before compilation because wheel 0.48.0's transitive
  `packaging` build dependency was not locked. Commit `43e3a6647c419547605154b098c7421aafdcd772`
  closed that dependency and the final canonical run passed.
- `2026-11-10T03-18-29Z-43e3a6647c41.md`: the first Phase 3 invocation used system Node 18 and
  stopped before browser tests. The corrected whole-lane rerun above used Node 25.6.1 and passed.

No stopped attempt produced or deployed an unauthorized runtime artifact.

## Runtime gate remains closed

Task 4.3 development and release compatibility are evidenced, but deployment remains stopped.
The last read-only runtime audit still showed a stopped/stale coordinator, a RECONSTRUCTING epoch,
no healthy accounting reconciliation, broker open orders/local open trades, less than 24 hours of
healthy shadow evidence, and unhealthy pgBackRest/PITR state. Exact pool scope, fixed USDT targets,
maintenance window, canary exposure, and rollback trigger are still operator-owned inputs. Those
gates must be resolved before using the separate pre-approvals for signed reads, backup, reset,
migration, deployment, restart, observe mode, or enforce canary actions.
