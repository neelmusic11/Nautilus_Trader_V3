# Phase 4 Task 4.3C release integration evidence

## Scope and startup classification

- Classification: hard-gate, critical trading/core integration development. Offline,
  default-off release verification was authorized; migration, deployment, coordinator or
  runner restart, signed Binance reads, accounting reset, allocation changes, observe/enforce
  activation, order activity, position activity and canaries remained prohibited.
- NT-V3 source head tested: `191e37b7511417529f4d5d6866a1f651cab469ba` on
  `codex/binance-accounting-phase4-integration`.
- Strategies source head tested: `3a034436884db407f62af83e54dc001cbe8908cd` on
  `codex/binance-accounting-phase4-integration`.
- NT-V3 tracked startup state was clean. The only final tracked changes before this evidence
  were `scripts/test-accounting-release.sh` and
  `tests/accounting/test_release_lane.py`. Strategies remained tracked-clean throughout.
- Existing untracked Phase 3/Phase 4 forensic records and `test-results/.last-run.json` were
  treated as protected artifacts. No reset, clean, checkout, overwrite or staging sweep was
  used.

## TDD release-lane change

The RED added contracts requiring the Phase 4 lane to collect the Task 4.3 SDK, revision-016
and compiled Binance adapter boundary, publish current immutable source hashes, build exactly
one final wheel for the Phase 4 run, build a provenance-labelled release-wheel image, and prove
installed-wheel origins from `/tmp` with `--import-mode=importlib`.

```text
python3 -m pytest -q \
  tests/accounting/test_release_lane.py::test_phase4_plan_collects_task43_and_checkpoints_later_tasks \
  tests/accounting/test_release_lane.py::test_phase4_task43_manifest_records_current_source_hashes \
  tests/accounting/test_release_lane.py::test_phase4_checkpoint_rejects_changed_task43_artifact
```

Initial result: `3 failed`, as intended. After the minimal release-lane implementation the same
command passed `3`. The complete release-lane unit file passed `75` at implementation time;
the full Phase 4 settings group subsequently passed `112`. `bash -n`, `git diff --check`, and
`STRATEGIES_REPO=... bash scripts/test-accounting-release.sh --check-planned phase4` were clean.

## Systematic discrepancy record

1. The first full run reached a source-tree adapter section and failed collection because the
   host vendored tree cannot import its compiled extension. This proved the source-tree check
   was not the installed release boundary. The duplicate host section was removed; the
   authoritative check runs only inside the release image from `/tmp`. Preserved record:
   `docs/sys_docs/_forensics/accounting/phase4/2026-11-09T18-18-40Z-191e37b75114.md`.
2. The next full run passed Phase 4 Python sections and then exhausted the filesystem during
   the wheel build. Read-only attribution identified the failed-build-only BuildKit cache ref
   `w60df0w4m7figbn4zwtbzodqg` (`9.055GB`, mutable, reclaimable, unshared), no dangling images,
   and no build containers. Preserved record:
   `docs/sys_docs/_forensics/accounting/phase4/2026-11-09T18-23-49Z-191e37b75114.md`.
3. The operator explicitly confirmed that external cache cleanup was expected and authorized.
   It restored `49.494GB` free. The exact approved follow-up command
   `docker buildx prune --filter 'id=w60df0w4m7figbn4zwtbzodqg' --force` then reclaimed `0B`
   because that exact ref was already absent. Image, container-state and volume inventory hashes
   were unchanged across the no-op command:
   - images: `4110b8a218805acb5ff97dd82d5005df5702998ff8185901f115c6e140107d14`
   - containers: `8abf2f943594ea79d806ebbae52db9538606c696e523466644e218065532fd70`
   - volumes: `c1b1e39afaed503f09160e4b895541796c93fdcef55ca6489eb080e07eb36830`
4. The first Phase 3 regression attempt stopped before browser execution because
   `@playwright/test` is intentionally not a repository dependency. `NODE_PATH` with the cached
   `npx` runner correctly reproduced the known two-runner conflict. The corrected run used the
   single temporary Playwright `1.65.0` installation for both CLI and imports, without changing
   a repository dependency. The focused browser boundary passed `16`, and the complete Phase 3
   rerun passed. The stopped run remains preserved at
   `docs/sys_docs/_forensics/accounting/phase3/2026-11-10T00-23-50Z-191e37b75114.md`.

## Fresh GREEN evidence

The exact Phase 4 command was:

```text
STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration \
  bash scripts/test-accounting-release.sh phase4
```

It passed:

- Phase 4 settings/release contracts: `112`.
- reuse/do-not-create: `1`.
- Task 4.2 + Task 4.3P revision-016, PostgreSQL concurrency, grants and recovery: `102`.
- Task 4.3 SDK: `143`.
- installed-wheel config/Futures/Spot adapter boundary: `303`.
- Strategies default-off/six-runner compatibility: `69`.

The automatic complete log is
`docs/sys_docs/_forensics/accounting/phase4/2026-11-10T00-15-55Z-191e37b75114.md`.

Additional exact gates passed:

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

PATH=/tmp/ntv3-task43-bin:$PATH \
STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration \
  bash scripts/test-accounting-release.sh phase3
```

The final Phase 3 run passed settings `21`, schema `63`, SDK `151`, attribution `39`, wallet
`134`, reset `49`, UI contract `55 passed / 1 skipped`, Playwright `16`, compiled installed
core `433`, and Strategies `106`. Its automatic log is
`docs/sys_docs/_forensics/accounting/phase3/2026-11-10T00-29-12Z-191e37b75114.md`.

The six real default-off entry paths were exercised by
`tests/test_strategy_accounting_entry_paths.py` in both Phase 4 and Phase 3 Strategies groups.
They preserved exact submitted quantities and made no reservation, claim or lease writes.
Cross-repository checks also proved that `strategies/shared/nui_bridge_actor.py` and
`tests/test_nui_bridge_portfolio_projection.py` are unchanged from Strategies
`6d27f97cd96031264db8f639232b73696dc17499`, and source
`nt_core_reconciled_portfolio_unscoped` remains present.

## Wheel, image and installed origins

- Wheel: `runner/wheelhouse/amd64/nautilus_trader-1.224.0-cp312-cp312-manylinux_2_36_x86_64.whl`
- Wheel SHA-256: `65e71de8586b57a84496f82ffb4416699741c92ffab99cf1080048173c9908ea`
- Image: `nt-v3-accounting-task43:191e37b75114`
- Image digest: `sha256:1063349604e0331fa48e61c02ba5c8cb10c5709eea28c89995b465f4a2d8b831`
- Image labels: source `accounting-phase4-task43`; revision
  `191e37b7511417529f4d5d6866a1f651cab469ba`; core mode `release-wheel`.
- Installed origins:
  - `/opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/adapters/binance/config.py`
  - `/opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/adapters/binance/execution.py`
  - `/opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/adapters/binance/futures/execution.py`
  - `/opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/execution/messages.cpython-312-x86_64-linux-gnu.so`

No `/work` module origin participated in the installed-wheel proof.

## Migration, grant and immutable evidence

- Revision 016 chains from `015_fix_nui_pnl_misattribution`.
- The Task 4.2/4.3P PostgreSQL lane exercised 015→016, exact 016→015 downgrade, and re-upgrade,
  including empty and populated lifecycle contracts, coordinator-role expiry, manager denial,
  generation fencing and direct-DML denial.
- Revision 014 and init migration 55 retained their frozen Git blob identities
  `b0435d02eaaa342c4d9f142be551a86600712fab` and
  `6189002137c9a714b94a6194fdb2e3f0919f03b3`.
- Current revision/grant SHA-256 values are:
  - revision 015: `f0cbf7368ad78c803c0a116eeb28e142f42464aa92e309285d51f0a6485c3685`
  - revision 016: `d2dde8c86b8d81ebed86ed7a1099f2ca56efd6fa00e9df5215ce02330572df1f`
  - role grants: `0f84444751ef8f3aa3c6683cfbbbd6b6447d6230106b79cfbcdb372f13914e34`
- Task 8 retained identity `account namespace + incomeType + tranId`, immutable raw hashes and
  field-name-only conflict diagnostics. The captured `TRANSFER/tranId=0` conflict remained one
  fail-closed evidence conflict; it was not normalized or split into another economics event.

## Screenshot evidence

The Phase 3 browser spec's auto-screenshot helper captured `89` PNG frames under the exact root:

`/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/tmp/screenshots/AccountingStrategyWallets/`

It captured after every non-click action and before/after every click. Representative terminal
frames include:

- `/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/011_after_trade_journal_loaded.png`
- `/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/tmp/screenshots/AccountingStrategyWallets/incomplete_shared_core_pnl_fails_closed/006_after_click_link_portfolio.png`

The dependency bootstrap failure occurred before a browser/page existed, so no meaningful error
frame could be captured. Earlier incident/reference frames were preserved.

## Remaining hard gates

Task 4.3C is offline release evidence only. It does not authorize Task 4.4, migration or runtime
mutation. Deployment remains stopped pending the parent checkpoint's sequential specification
and quality/security approvals and the operator-owned gates, including exact pool selection,
approved per-strategy fixed targets with the 10% HOUSE remainder, flat/orderless evidence,
fresh signed reset/conservation/rebuild, healthy reconciliation and required soak/funding
evidence, backup/provenance, maintenance window, bounded canary exposure and rollback criteria.
No deployment, restart, signed read, backup, migration, reset, allocation, mode change, order,
cancel, position closure or canary action occurred during this task.
