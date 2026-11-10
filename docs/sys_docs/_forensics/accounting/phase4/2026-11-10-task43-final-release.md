# Phase 4 Task 4.3 final release evidence

Date: 2026-11-10 (Asia/Dubai)

This is offline development and release evidence only. It does not authorize a signed Binance
read, database backup, reset, migration, image deployment, restart, mode change, order, cancel,
position closure, or canary activation.

## Audited source

- NT-V3 commit: `354b7338dd76ff34ff1953f39e3b09437f589db7`
- NT-V3 Git tree: `df871071e8e0c6b80670dd8a9d1068fdfdb1504d`
- Clean release-context input tree SHA-256: `f13e47fd6d0c92e914c4af7fddec6ea48983a812bf90a3f3d41ca41eb22265dc`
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

- settings and release contracts: `118 passed`
- reuse/do-not-create contract: `1 passed`
- Task 4.2 + Task 4.3P revision-016/PostgreSQL/grant/recovery lane: `113 passed`
- Task 4.3 SDK lane: `143 passed`
- installed release-wheel Binance/core lane: `303 passed`
- Strategies default-off/six-runner lane: `69 passed`

Complete automatic log:

`docs/sys_docs/_forensics/accounting/phase4/2026-11-10T03-46-25Z-354b7338dd76.md`

Log SHA-256: `43a9f609b08f28a5d446d9117603e3dfa01b0d7b6cf7acc6d6c26bd6fa253b32`

## Wheel, materials, and image provenance

- Wheel: `nautilus_trader-1.224.0-cp312-cp312-manylinux_2_36_x86_64.whl`
- Wheel bytes: `121847969`
- Wheel SHA-256: `d3d83d227f011c657e1bcfb2d548e075fad2403648bb0571a1de7692441b2272`
- Collected build-materials SHA-256: `d1b66327da56a278f2e21783d181bbc7edb7a755b5f55a969de67b1f0d27981b`
- Image: `nt-v3-accounting-task43:354b7338dd76`
- Immutable image digest: `sha256:7a3b91edc2109dc6c7c010f4197a285cc4fdecfbea8966544f7fab8df3fa0c12`
- Image labels bind the exact commit, branch, clean input-tree SHA, materials SHA, wheel SHA,
  `release-wheel` core mode, and source `accounting-phase4-task43`.

Installed origin proof resolved config/common/Futures modules under
`/opt/ntv3-venv/lib/python3.12/site-packages/` and resolved
`nautilus_trader.execution.messages` to the compiled CPython `.so`. No `/work` source module
participated in the 303-test installed-wheel lane.

The image-embedded materials report proves the active project compiler, not merely the rustup
default outside the source directory:

```text
rustc 1.93.1 (01f6ddf75 2026-02-11)
release: 1.93.1
cargo 1.93.1 (083ac5135 2025-12-15)
```

The wheel build asserts both versions after `WORKDIR /build/nautilus_core` and before the wheel
command. The release gate independently rejects a materials report that does not contain all
three exact version lines.

Pinned build inputs:

- `runner/release-build-materials.env`: `d927d1db429bffd2c4678ee202af02c1b85b9c21dcfac66ad1931bed8a0d70ad`
- `runner/requirements-ntcore-build.lock`: `7665be65696c360377b97df8299cd50102ee749ecefb573a054436c84f4877ab`
- `runner/requirements-runtime.lock`: `d5d172c3c015505b33303b3514c531f6aa4ff62b4bf18d819915142fb911f2bb`
- `nautilus_core/rust-toolchain.toml`: `b1de581368035db80c693eda64567b0e59252e3584d3749361d837c757b809e7`
- `runner/Dockerfile.ntcore-wheel`: `227929117bea01df740ccdefa071c21e1bcac322b67bd10727ae0172cbf7a90d`
- `runner/Dockerfile`: `b23551af733257779769c4ce1e13ea8131fcebab38c140a92f3c3e917be48563`
- `scripts/build-nautilus-wheel.sh`: `52fbd6aa3f6fed1c36ac682f900c16b754f97bed8ba12d6b4148543a88a1a15f`
- `scripts/test-accounting-release.sh`: `27c03bfa8460b31bba6f83337e4f8d348401fb3b973406deb65a3ae37a366c56`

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

The complete source/UI lane at the immediately preceding code-equivalent head passed:

- settings: `21 passed`
- schema: `63 passed`
- SDK: `151 passed`
- attribution: `39 passed`
- wallet: `134 passed`
- reset: `49 passed`
- UI contract: `55 passed, 1 skipped`
- Playwright: `16 passed`
- Strategies: `106 passed`

Corrected automatic log:

`docs/sys_docs/_forensics/accounting/phase3/2026-11-10T03-22-04Z-43e3a6647c41.md`

Log SHA-256: `dacfa8f526a905c3fb2d00503e1a70a30921eb0fe0cd8294977753324d0ab697`

After correcting the Rust override, the exact five-file Phase 3 compiled-core boundary was rerun
against image `nt-v3-accounting-task43:354b7338dd76`. It first read the embedded 1.93.1 compiler
lines above, then passed `433` tests from `/tmp` with `--import-mode=importlib`. The only changes
since the complete Phase 3 lane are the toolchain file and offline release guards/tests; accounting,
SDK, adapter, Strategies, and UI source are byte-unchanged.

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

- `tests/accounting/test_release_lane.py`: `81 passed`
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
- `2026-11-10T02-59-52Z-43e3a6647c41.md`: the first apparently complete artifact was rejected by
  independent specification review. Its project-local `rust-toolchain.toml` selected `stable`, and
  the collected materials proved Rust/Cargo 1.99.1 rather than the intended 1.93.1. That wheel
  (`65e71de8...`) and image (`sha256:3fde8b...`) are explicitly superseded and are not approved
  release artifacts. Commit `354b7338dd76ff34ff1953f39e3b09437f589db7` made the toolchain file
  exact, moved assertions inside the project directory, and made the release lane validate the
  collected compiler evidence before building the image.

No stopped attempt produced or deployed an unauthorized runtime artifact.

## Runtime gate remains closed

Task 4.3 development and release compatibility are evidenced, but deployment remains stopped.
The last read-only runtime audit still showed a stopped/stale coordinator, a RECONSTRUCTING epoch,
no healthy accounting reconciliation, broker open orders/local open trades, less than 24 hours of
healthy shadow evidence, and unhealthy pgBackRest/PITR state. Exact pool scope, fixed USDT targets,
maintenance window, canary exposure, and rollback trigger are still operator-owned inputs. Those
gates must be resolved before using the separate pre-approvals for signed reads, backup, reset,
migration, deployment, restart, observe mode, or enforce canary actions.
