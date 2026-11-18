# Task 4.4 release proof — review-ready, not deployed

## Classification and boundaries

- The latest candidate artifact was built at `2026-11-18T08:04:15Z` from the isolated NT-V3 worktree on `codex/binance-accounting-phase4-integration` at `24889695a14f8259faa45015d6c15819107c66a8` and the isolated Strategies worktree at `ce0fbe1493e8d48c902c8fb8a63047376f696900`. Its canonical Phase 3 run exposed the product-state notification race described below, so it is disqualified and requires replacement from the next clean committed head.
- The first canonical Phase 4 attempt at `cc90827cb4100f36af17d084ec5232858a1db6b4` ended normally through the release lane's failure trap with `FAIL (exit 1)` during wheel export because the destination reported `no space left on device`; it was invalidated and is not counted.
- The host reboot occurred independently more than an hour later and was adopted as external runtime drift. No runtime restart was initiated by this task, and no live container was restarted, replaced, or altered by it.
- Runtime remained outside the release lane: deployed database revision 014, accounting modes off, and no deployment, migration, signed Binance read, accounting reset, allocation/baseline change, order action, position action, or display-mode enablement occurred.
- Deployed revision 014 and frozen init migration 55 were not modified. Their Git object hashes are `b0435d02eaaa342c4d9f142be551a86600712fab` and `6189002137c9a714b94a6194fdb2e3f0919f03b3`; SHA-256 values are `17ff8bd3145c6ac1465c5c02d72ad18d2f5b3e9f25c2ca74aaffc701a1c79312` and `3bbed4b45e9c41bf0b77653a2303194fcfeca49001a3cfe620f0a3c648fa79e2`.

## RED/GREEN and candidate chronology

1. `bae8d6b20163097543051f7eb1ec73d01258a7e2` added exact Phase 3 reuse of a validated Task 4.4 image. The first candidate failed because installed-wheel core tests could not import the repository-only `nui` package. Candidate `sha256:ffa90b3cb769c05247046a0ef1f5648f1b18fb0d5c3872898d585902af3f991b` was recorded, confirmed unused by containers, removed, and its builder cache pruned.
2. `b34f950b3cef817e40d220149b046b95767d1571` added the narrow read-only `/release-test-deps/nui` mount and `PYTHONPATH`, while retaining `/tmp` execution and site-packages origin checks. The second candidate exposed a future-time fixture evaluated during module collection. Candidate `sha256:dba6eb8152690150f61c1b3fe1feb868fca2351648cc96a7243d01f47c4702d4` was recorded, confirmed unused, removed, and its builder cache pruned.
3. `3d0667af9708cd81aea71e4111bde6411c609943` constructs the future timestamp at test execution. `b1d051609241d71369820945a0a7071418d22785` aligned the risk-calendar reset test contract, and `ea594dc56e06de4e083dafc315656ba36e87e345` completed the Account screenshot chain. The resulting `3d0667a` image passed its automated lanes but was later disqualified by visual review: first Portfolio paint transiently rendered unknown capital/PnL as zero. Its metadata was recorded, it was confirmed unused by containers, and it was removed before replacement.
4. RED at the final source line held the real capital-summary response and failed synchronously on `Allocated equity first post-click paint`, receiving `$0`. GREEN at `a7a0a63f5ad12b8d4dac3668e9d011ec80b4803c` uses endpoint-specific `capitalSummaryLoading` state so legacy fallback is permitted only after the capital-summary request settles. Complete known zero and settled HTTP 503 fallback each remain covered and passed.
5. Only after source, deterministic dist, tests, manifest, and evidence wording were committed together at clean head `a7a0a63` was the disqualified `3d0667a` image removed and one replacement Phase 4 wheel/image built. Canonical Phase 3 then reused that exact image and did not rebuild.
6. Specification re-review found that the held-response assertions ran after frame 006 was captured. RED added a required `afterPortfolioClickBeforeAfterShot` option and failed `pending cards asserted before frame 006`, received `false`. GREEN at `24889695a14f8259faa45015d6c15819107c66a8` invokes the hook after the Portfolio click and immediately before the after-click screenshot; it asserts all six dependent values are em dashes while the capital-summary response remains held. Phase 4 passed and produced candidate `sha256:7cf43d9cc36cbfd31c44d763393617ec29fceb78d5b478e0abd04c8e06db64aa`.
7. Canonical Phase 3 at `2488969` deterministically failed the new pre-frame hook on `Allocated equity first post-click paint`, receiving `$0`. This showed that the intercepted request could be pending while React had not been notified of the `capitalSummaryLoading` false-to-true transition; unrelated unlock updates had masked the race in the focused run. The failed Phase 3 evidence and error screenshot are retained.
8. RED added an explicit source contract requiring a force update on that transition and failed `1/1` because the transition block was absent. The DB-backed flow now also waits for a promise resolved only after the capital-summary route has fetched its response and entered the held state, before Portfolio is clicked. GREEN changes only the null-summary, settled-to-loading transition: it sets `capitalSummaryLoading=true` and immediately calls `_ntForceUpdate()`. Initial loading, complete known zero, and the settled HTTP 503 legacy fallback remain distinct and covered. Focused UI passed `1/1`, UI contracts passed `55` with `1 skipped`, and the full UI spec passed `17/17` before this source/test/manifest/proof state was committed.

The two failed pre-final candidates remain preserved as forensic evidence in:

- `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T04-38-09Z-bae8d6b20163.md`
- `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T05-02-15Z-b34f950b3cef.md`

The disqualified `3d0667a` successful-run evidence remains at `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T05-25-41Z-3d0667af9708.md`; it is retained for chronology and is not final release proof.

The disqualified `2488969` Phase 4 PASS and Phase 3 FAIL evidence remain at:

- `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T08-04-15Z-24889695a14f.md`
- `docs/sys_docs/_forensics/accounting/phase3/2026-11-18T08-24-24Z-24889695a14f.md`

## Prior Phase 4 artifact — disqualified after canonical Phase 3 failure

- Canonical command: `STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration bash scripts/test-accounting-release.sh phase4`
- Successful generated Phase 4 evidence: `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T08-04-15Z-24889695a14f.md`
- Image: `nt-v3-accounting-task44:24889695a14f`
- Image ID and repo digest: `sha256:7cf43d9cc36cbfd31c44d763393617ec29fceb78d5b478e0abd04c8e06db64aa`
- Image size: `1370377041` bytes
- OCI revision/source/mode: `24889695a14f8259faa45015d6c15819107c66a8`; `accounting-phase4-task44`; `release-wheel`
- Build input tree SHA-256: `ef84469e90b64948f8e3e13acc60a9437ddb26d98d91186af1263160182c2029`
- Materials SHA-256: `1a4773e4c3780274888ef1fec64d785ef11f9057271769b1332470923352c4b8`
- Wheel: `nautilus_trader-1.224.0-cp312-cp312-manylinux_2_36_x86_64.whl`
- Wheel SHA-256: `c123c853b7a8500478b37b982d6e08dd53a81424a1d73be472563dd0f2cc8bf9`
- Runtime imports resolved from `/opt/ntv3-venv/lib/python3.12/site-packages`; compiled messages resolved to `/opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/execution/messages.cpython-312-x86_64-linux-gnu.so`. Tests executed from `/tmp` with importlib.

Phase 4 results: settings/release contract `125 passed`; reuse contract `1 passed`; Task 4.4P migration/grant/concurrency `138 passed`; SDK `168 passed`; Strategies shared/fill/risk/six-path `578 passed`; Task 8 identity `228 passed`; installed-wheel core `486 passed, 1 skipped`.

These Phase 4 results remain valid historical evidence, but canonical Phase 3 failed the pending first-paint assertion. The image is therefore not a release artifact and must be removed before the replacement build.

## Canonical Phase 3 reuse and historical boundaries pending replacement rerun

- Canonical Phase 3 reused `nt-v3-accounting-task44:24889695a14f` with digest `sha256:7cf43d9cc36cbfd31c44d763393617ec29fceb78d5b478e0abd04c8e06db64aa`, exact revision/source/mode/tree/materials/wheel labels, and no wheel or image build. It passed settings/reuse `21`, schema `63`, SDK `176`, attribution `39`, wallet `134`, reset `49`, and UI contract `55` with `1 skipped`, then failed the full Playwright lane `16 passed, 1 failed`; later boundaries did not run. Failed evidence: `docs/sys_docs/_forensics/accounting/phase3/2026-11-18T08-24-24Z-24889695a14f.md`.
- At the earlier `a7a0a63` source/test head, the canonical Task 4.4 selected accounting filter passed `335` with `633 deselected` and one known deprecation warning. An additional NUI-plan diagnostic filter passed `445` with `523 deselected`; it was supplemental, not a substitute for the canonical result.
- Full accounting at the earlier `a7a0a63` source/test head passed `968` with one known deprecation warning.
- At that earlier head, standalone Task 8 identity passed `228`, and settings/release-manifest/default-off passed `125`. These non-build boundaries require a fresh run after replacement Phase 4 and Phase 3 succeed.
- Phase 4 planned checkpoint passed with the required Strategies repository. A prior metadata-only invocation omitted `STRATEGIES_REPO` and exited `3` before collection; it performed no build or state change.
- Phase 4 list output: 144 lines, SHA-256 `3c73098dca648fe8d1e463ae4814ca87a06698d4ef575aa752a6852561b81d45`. Phase 3 list output: 60 lines, SHA-256 `6fe1e00769aadcdd2ccb2e0545cc2391d8183d8420c51bc142e0ceaef8245a54`.
- The reviewed scoped Ruff command passed: `python3 -m ruff check alembic/versions/016_fixed_capital_reservations.py nui/sdk/client.py tests/accounting`. Scoped cross-repository `py_compile`, worktree/index/range `git diff --check`, manifest/default-off, and immutable-file checks passed.
- A supplemental broad historical-range Ruff audit found pre-existing `I001` import ordering in `nautilus_core/tests/integration_tests/adapters/binance/test_execution_spot.py`, introduced at `42e892a` and outside the reviewed Task 4.4 Ruff scope. It is recorded as non-blocking debt and was not edited.

## UI and cleanup proof

- The DB-backed unknown-PnL flow preserves separate account truth: Portfolio unknown values remain em dashes, then Account reports its independent stale signed-account authority and unknown wallet balance rather than zero or an unscoped core snapshot.
- The corrected critical chain contains `001_after_visit_root.png` through `011_after_click_account.png` under `tmp/screenshots/AccountingStrategyWallets/incomplete_shared_core_pnl_fails_closed/`: Portfolio before/after at 005/006, settled capital summary at 007, Logs & Reports before/after at 008/009, and Account before/after at 010/011.
- Protocol-qualified frame `006_after_click_link_portfolio.png` was captured only after the route-interception promise proved the response was actively held and the hook asserted em dashes for all six dependent cards with no false `$0`; its post-full-run SHA-256 is `d45942bebd6ddca85bbdfc68d414bc22cf2f4b88f3653935f9e7d3c1f1669041`.
- The synchronized focused flow passed `1/1` in 10.9 seconds, and the full UI spec passed `17/17` in 34.3 seconds. Complete known-zero and settled HTTP 503 fallback remain in the passing full lane. Current UI inventory is 100 PNG files and zero error frames.
- The Task 4.4 source-manifest checkpoint passed `2/2` after the manifest was advanced to `nt_data.js` SHA-256 `90835fdf6479a99511647deea20dd9f102463ffcd83ad516c822041ee3727ab1`, frontend contract SHA-256 `df58ee9c348847d09b74ed39211d9d4fb43e2494fd6f80fd45333e2c4a67e93f`, and UI spec SHA-256 `3c5ce80defaff7c634736d2bf377e8a9ba423d1f1c7c026fc957580cdfa0f932`.
- The exact private `@playwright/test@1.65.0` bootstrap and its four-link root shim were validated, used for canonical Phase 3, then removed. The pre-existing frontend `node_modules` remains intact.
- No disposable test container remains, and no container references the disqualified `2488969` image. Protected generated evidence, screenshots, and test results are preserved and will not be staged.
- The prior qualification cleanup reclaimed `12.14GB` and left builder cache at `0B`. The later disqualified candidate created new build cache; after its source/test successor is committed, the candidate image and its cache must be removed and the zero-cache prebuild state reverified.

## Handoff status

Task 4.4E is reopened at a synchronized, protocol-qualified pre-build candidate with Strategies head `ce0fbe1493e8d48c902c8fb8a63047376f696900`. After this source/test/manifest/proof state is committed, the disqualified `2488969` image digest `sha256:7cf43d9cc36cbfd31c44d763393617ec29fceb78d5b478e0abd04c8e06db64aa` must be recorded, confirmed unused, and removed before exactly one replacement Phase 4 build and exact Phase 3 reuse. Nothing in this proof authorizes deployment or any live accounting/trading action.
