# Task 4.6 local verification handoff — final 6eb28f evidence, not deployed

## Scope and hard stop

- Final NT-V3 source/test head: `6eb28f132373e1d9c852b7c3396bf427b121a3f1`; Git tree `e7a8db239129d7248d332e0996184d085aaba6f8`.
- Final Strategies head: `ce0fbe1493e8d48c902c8fb8a63047376f696900`; Git tree `115abab17721ec1fa3dfcc35b53eb5e03d67fab7`.
- Task 4.6 was offline verification only. No deployment, live migration, signed Binance read, accounting reset, allocation/baseline change, display/enforcement mode change, operational container restart/replacement, order action or position action occurred. Task 4.7 remains stopped.
- Protected generated Phase 3/Phase 4 evidence, Playwright screenshots and `test-results/` remain untracked. They were not staged, cleaned or incorporated into source commits.

## Attempt classification and authorization chronology

Three distinct histories are retained and must not be conflated:

1. **Initial `0cc25df` bootstrap failure, no artifacts.** The first canonical Phase 4 invocation at `2026-11-18T15:38:40Z` stopped in the pre-artifact UI section because `@playwright/test` was absent. The trapped failure is preserved byte-for-byte as `task46-local-verification/phase4-first-attempt-fail.md` (SHA-256 `8cda1856308083f49d0e42b86387683e879ec942607b9d0d1e0a9aa8c9db8361`). Read-only pre-retry inspection proved all three `0cc25df3c097` Task 4.6 tags absent, builder cache `0B`, no independent build/test client, no Task 4.6 disposable container and clean tracked/index state in both repositories.
2. **Authorized `0cc25df` retry, later invalidated.** The parent hard-gate authorization allowed one retry only because the first attempt produced zero artifacts. It required the trapped failure to remain, exact tag absence, and an external `@playwright/test@1.65.0` runtime with exactly four ignored root links (`.bin/playwright`, `@playwright/test`, `playwright`, `playwright-core`) resolving the CLI and all three packages to the same private temporary prefix. The retry Phase 4 and exact-image Phase 3 lanes passed, but a later required real relay startup probe proved the relay image could not import `relay.py`: `nui.sdk.settings` required Pydantic and the image did not contain it. The exact failure is retained in `relay-runtime-smoke.log` (SHA-256 `2b9ad7374bb05a1d3de1e30f95c93fed6fce45602b4c5513b1a285791c8812d6`). The `0cc25df` runner, manager and relay set is therefore an **invalid non-release candidate**. Its IDs/labels/zero references were recorded in `invalid-0cc-artifact-inventory.log`; only its exact tags/images were removed as recorded in `invalid-0cc-artifact-removal.log`. Its raw Phase 4/Phase 3 logs remain historical invalid-attempt evidence and are not counted as final release proof.
3. **Final `6eb28f` release candidate.** TDD added the exact relay dependency and mandatory offline component-runtime smokes, producing NT head `6eb28f132373e1d9c852b7c3396bf427b121a3f1`. At the final pre-build gate, the exact three `6eb28f132373` tags were absent, tracked/index inputs were clean, builder cache was `0B`, no build client/disposable container/release context existed, and `90G` was free. A new private Playwright 1.65.0 runtime was audited with the same four-link contract. Parent authorization then permitted exactly one canonical Phase 4 build and, only after it passed, exactly one canonical Phase 3 exact-runner reuse. No retry or rebuild occurred.

The detailed initial authorization facts remain in `retry-decision-chronology.json`; `index.json` binds both invalid `0cc25df` history and final `6eb28f` evidence without treating the former as release success. Index schema 4 covers all `37/37` non-index files in the 38-file bundle by exact byte count and SHA-256. Its nine explicitly added historical records classify the invalid-attempt plan/state snapshots, three failed manager probe iterations, the passing-but-rejected `0cc25df` manager smoke, and the `0cc25df` manager/relay closure captures. The generic closure/smoke filenames are historical `0cc25df` evidence only; final `6eb28f` smokes and closure hashes remain captured in `phase4-canonical-final-6eb28f1.log`.

- Final `index.json`: `37017` bytes; SHA-256 `3a92dc3dcad75d57cc66db78940596c21ba178f2d6fbe1ad81863ac5fa4d8a5e`.
- Final `retry-decision-chronology.json`: `10572` bytes; SHA-256 `5a9ff87fe1534f68ef6fb22456f1c1d18811f75b9b2d11801bd99bd4776c242b`.
- Final documentation-integrity transcript: `3821` bytes; SHA-256 `358e258e6d284b7269f0e6911aeaefa01fcc350122e3e1bfaeba831afb1e703c`; unique non-index coverage `37/37`, with no unindexed or stale local file record.

## Final canonical Phase 4 and artifacts

The sole final artifact-producing command passed:

```text
STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration bash scripts/test-accounting-release.sh phase4
```

- Durable raw log: `task46-local-verification/phase4-canonical-final-6eb28f1.log`; `334390` bytes; SHA-256 `cbe9db4cc7078edbcd5ea1daa0859d4cca804bad10c64f6c4561bc50ba9bf14f`; explicit `TASK46_PHASE4_EXIT=0`.
- Generated evidence: `2026-11-18T18-08-14Z-6eb28f132373.md`; SHA-256 `2718fc8668d403d7271693e2f60a21cf089b1d43795f9e2b59087874471324fd`.
- One clean archive/release context was created and removed by the lane trap.
- One release wheel: `nautilus_trader-1.224.0-cp312-cp312-manylinux_2_36_x86_64.whl`, `121849754` bytes, SHA-256 `c123c853b7a8500478b37b982d6e08dd53a81424a1d73be472563dd0f2cc8bf9`.
- Build-materials SHA-256: `1a4773e4c3780274888ef1fec64d785ef11f9057271769b1332470923352c4b8`.
- Release-input-tree SHA-256: `184a194dd4c93cfe4d72d13c0347406d3db34c291d8814ec3c110b492e71713d`.

Final isolated images:

| Component | Tag | Image ID/repo digest | Size |
| --- | --- | --- | ---: |
| Runner | `nt-v3-accounting-task46-runner:6eb28f132373` | `sha256:b02b9b6cf0997cb59703315043a36b1d9ff9291f9c5e93726078a72278771280` | `1370376547` bytes |
| Manager | `nt-v3-accounting-task46-manager:6eb28f132373` | `sha256:e87562cfbf0d0ff8605e839b94c97aaf37eee9a3b65135f14d1ca783cb398000` | `490343995` bytes |
| Telegram relay | `nt-v3-accounting-task46-telegram-relay:6eb28f132373` | `sha256:2fa05521af1346066776b2f6c17526078494823d67f3747da1707d05c9f910c3` | `275536973` bytes |

All three carry revision `6eb28f132373e1d9c852b7c3396bf427b121a3f1`, source `accounting-phase4-task46`, input tree `184a194dd4c93cfe4d72d13c0347406d3db34c291d8814ec3c110b492e71713d`, branch `codex/binance-accounting-phase4-integration` and their exact component labels. The runner additionally carries `release-wheel`, materials and wheel labels. No `latest` tag was changed.

Final Phase 4 section results were: settings/release `139 passed`; reuse contract `1 passed`; fixed-capital/disposable-PG `163 passed`; SDK `168 passed`; manager backend `135 passed`; frontend `115 passed, 1 skipped`; Playwright `43 passed`; Strategies six-path/shared/fill/risk `578 passed`; Task 8 identity `228 passed`; installed-wheel core `486 passed, 1 skipped`. Imports resolved from `/opt/ntv3-venv/lib/python3.12/site-packages`; compiled execution messages resolved to `messages.cpython-312-x86_64-linux-gnu.so` while tests ran from `/tmp` with importlib.

## Component content, real runtime smokes and dependency closures

The canonical lane verified manager revision 016, accounting admin/routes/settings, `nt_data.js`, source JSX and compiled dist hashes inside the manager image, plus relay queries, bot handler, settings and formatter hashes inside the relay image.

Both network-isolated real runtime probes passed with `--pull=never --rm --network none` and no database/Redis/external-service connection:

- `MANAGER_OFFLINE_SMOKE=PASS`: real app construction/imports, accounting/reports routes, revision 016 and served static assets.
- `RELAY_OFFLINE_SMOKE=PASS`: real `relay.py` import and `Relay()` construction, plus bot handler, queries, formatter and `nui.sdk.settings`; Pydantic resolved as exact version `2.14.3`.
- Manager sorted `pip freeze --all` SHA-256: `b06efcd79436bec2066c5793c64d526f0b479d7d60e7a036e8e9fbdd7798f3bc`.
- Manager sorted `dpkg-query` SHA-256: `332a1a093daa14d9250cd77167017e36702f3a8f4d685caa0cb68163af5ae950`.
- Relay sorted `pip freeze --all` SHA-256: `e2e73567d7d1ca0f70863fdf2b362617c29aaab29f297478d448157f9c74d132`.
- Image IDs were identical before and after the smokes, and container-reference counts were zero.

## Canonical Phase 3 exact-image reuse

Only after Phase 4 passed, the canonical Phase 3 command reused the exact runner above without a wheel/image build or retag:

- Durable raw log: `task46-local-verification/phase3-canonical-reuse-final-6eb28f1.log`; `114672` bytes; SHA-256 `47943e628f8afe088abfc474958a5bd5bbaecdd303841b08b6f95c60e6e7bb17`; explicit `TASK46_PHASE3_EXIT=0`.
- Generated evidence: `../phase3/2026-11-18T18-31-43Z-6eb28f132373.md`; SHA-256 `ee0da506416557e4fa78c260a72b3c8396a5d965207ad44a041ce865c04b0d46`.
- Reused digest/source/revision/tree/materials/wheel labels matched the Phase 4 runner exactly.
- Results: reuse contract `21 passed`; schema `64 passed`; client/SDK `176 passed`; attribution `39 passed`; wallet `141 passed`; reset `49 passed`; frontend contract `68 passed, 1 skipped`; UI `43 passed`; exact-runner core `453 passed`; Strategies `187 passed`.

The generated Phase 4 and Phase 3 evidence headers say the Strategies reference is “not yet tested.” That phrase describes the initial reference at evidence-file creation time, but is stale when the completed file is read as a final summary: the same immutable outputs later contain `578 passed` and `187 passed`. The generated evidence files were not edited. This handoff and the indexed raw logs are the authoritative clarification.

## Final-head non-build verification

Before the final build, exact `6eb28f` durable gates passed:

- Selected accounting: `363 passed, 638 deselected, 1 warning`; `selected-accounting-6eb28f1.log`; SHA-256 `ea9a0ae015f6a06921fd8f408b1ddff4ae410d96f8de80dbd06c83d6e3faa757`.
- Full `tests/accounting`: `1001 passed, 1 warning`; `full-accounting-6eb28f1.log`; SHA-256 `3279a2bbbbc2f3ed3a2c02d1208e6be57856b1c0b8d26bcadaf3985fa7dcbc47`.
- Supporting gates: release contract `93`, Task 4.5 backend `135`, Task 8 `228`, frontend `115 passed, 1 skipped`, Strategies `578`; `supporting-gates-6eb28f1.log`; SHA-256 `6aba52f259e102e3eac02a7ce160979bf7ee98d43556dbb8b6887aef18400a84`.
- Standalone full UI: `43 passed`, `42` flow directories, `349` PNGs and exactly two required insufficient-capital error frames; `ui-6eb28f1.log`; SHA-256 `9517d7c69310ecb702d42c266aa9728ce87d760e0db28dffe8136cd1ceba77dc`.

Earlier retained focused property/economic, default-off/account-authority, compiled compatibility, broader regression and Strategies logs remain useful supporting evidence. Their `0cc25df` product artifact references are historical only; final release authority comes from the complete `6eb28f` selected/full/supporting/UI gates and canonical Phase 4/Phase 3 lanes.

## NUI incident and screenshot protocol

- Final canonical UI result: `43 passed`.
- Current protocol inventory: `42` flow directories and `349` PNGs. One request-only test intentionally has no flow directory.
- Exactly two error frames exist, both required outcomes: `task45_insufficient_house/014_error_insufficient_house.png` and `task45_insufficient_strategy_free_capital/014_error_insufficient_strategy_free_capital.png`.
- Critical final canonical held-response Portfolio frame: `tmp/screenshots/AccountingStrategyWallets/incomplete_shared_core_pnl_fails_closed/006_after_click_link_portfolio.png`; SHA-256 `160aaa65dcd9744be4298519287eee9b6dd0be8f1c80a52553ccae17c113e360`. All six dependent capital/PnL cards are unavailable rather than false zero while the response remains held. Account truth remains independently gated.

## Immutable inputs, cleanup and no-runtime proof

- Deployed revision 014 remains unchanged: SHA-256 `17ff8bd3145c6ac1465c5c02d72ad18d2f5b3e9f25c2ca74aaffc701a1c79312`.
- Frozen init migration 55 remains unchanged: SHA-256 `3bbed4b45e9c41bf0b77653a2303194fcfeca49001a3cfe620f0a3c648fa79e2`.
- Final manager/relay runtime-smoke containers auto-removed; each final Task 4.6 image has zero container references. No disposable Task 4.6 container or release context remains.
- The exact four-link Playwright shim and private temporary runtime were removed and proved absent; frontend `nui/manager/static/v3/node_modules` was preserved.
- After all tests and inventory, `docker builder prune -af` reclaimed `12.75GB`; builder cache is now `0B`. `docker image prune -f` reclaimed `0B`; dangling-image count is zero.
- Final Task 4.6 IDs above, historical Task 4.4 image `sha256:f141d04939103934bc2198c91a11d51a562cde95416b0a59da6541788963005d`, operational runner `sha256:3fdcf7ab80359cb51f319524646c696017ccf022e482b33bed355416e8446925`, manager `sha256:a0ab4e818341f21ccc22c877137eea0364bb5b87cda0ed3ea675f6a61920eda3` and relay `sha256:904caf1bae6e76aa4cc037359b83eecbe0f630f049317aaf195b30700f5f3504` remained unchanged after cleanup.
- Final filesystem free space was `88G`. No build process remained. NT-V3 and Strategies tracked/index states were clean before this documentation refresh.
- Cleanup transcript: `final-cleanup-6eb28f1.log`, SHA-256 `56b5a8bb0620133c5c6c94a50a2cc36cfd80b624f17cdaff54de9b643cb5988f`. Final live artifact/status audit: `final-post-cleanup-audit-6eb28f1.log`, SHA-256 `614a1bfe987b3c82ab89b563a9d85b9a07d0310bb92c604f12f40608eab0777d`.

## Review handoff

Task 4.6 local verification is complete at the final heads above. The intended tracked scope is:

1. this handoff;
2. the authoritative Task 4.6 status/checklist update;
3. `task46-local-verification/index.json` and `retry-decision-chronology.json`; and
4. the dedicated raw-log bundle, including preserved invalid-attempt and final `6eb28f` transcripts.

Fresh sequential specification and quality/security reviews are clean. This scoped verification/documentation commit closes Task 4.6 evidence collection only. This handoff does not authorize Task 4.7 or any live accounting/trading action.
