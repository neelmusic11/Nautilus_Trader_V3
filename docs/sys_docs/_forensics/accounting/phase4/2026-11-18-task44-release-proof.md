# Task 4.4 release proof — review-ready, not deployed

## Classification and boundaries

- The final artifact was built at `2026-11-18T08:39:34Z` from the isolated NT-V3 worktree on `codex/binance-accounting-phase4-integration` at `8c07a124c6c05d79308b55753fb74df0ec81ece4` and the isolated Strategies worktree at `ce0fbe1493e8d48c902c8fb8a63047376f696900`. Canonical Phase 4 and exact-image Phase 3 reuse both passed from those exact clean heads.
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
9. Commit `8c07a124c6c05d79308b55753fb74df0ec81ece4` aligned the source, tests, deterministic dist, manifest, and proof before artifact invalidation. The unused `2488969` candidate was then removed and its builder cache pruned to zero. One clean-cache replacement Phase 4 wheel/image was built; canonical Phase 3 reused that exact image without rebuilding and passed its complete lane.

The two failed pre-final candidates remain preserved as forensic evidence in:

- `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T04-38-09Z-bae8d6b20163.md`
- `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T05-02-15Z-b34f950b3cef.md`

The disqualified `3d0667a` successful-run evidence remains at `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T05-25-41Z-3d0667af9708.md`; it is retained for chronology and is not final release proof.

The disqualified `2488969` Phase 4 PASS and Phase 3 FAIL evidence remain at:

- `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T08-04-15Z-24889695a14f.md`
- `docs/sys_docs/_forensics/accounting/phase3/2026-11-18T08-24-24Z-24889695a14f.md`

## Final Phase 4 artifact

- Canonical command: `STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration bash scripts/test-accounting-release.sh phase4`
- Successful generated Phase 4 evidence: `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T08-39-34Z-8c07a124c6c0.md`
- Image: `nt-v3-accounting-task44:8c07a124c6c0`
- Image ID and repo digest: `sha256:f141d04939103934bc2198c91a11d51a562cde95416b0a59da6541788963005d`
- Image size: `1370375280` bytes
- OCI revision/source/mode: `8c07a124c6c05d79308b55753fb74df0ec81ece4`; `accounting-phase4-task44`; `release-wheel`
- Build input tree SHA-256: `a695b13eb7a2b14c20ffc2f6a6463edcd526fc6c332bfa55091e920cb51fc7b7`
- Materials SHA-256: `1a4773e4c3780274888ef1fec64d785ef11f9057271769b1332470923352c4b8`
- Wheel: `nautilus_trader-1.224.0-cp312-cp312-manylinux_2_36_x86_64.whl`
- Wheel SHA-256: `c123c853b7a8500478b37b982d6e08dd53a81424a1d73be472563dd0f2cc8bf9`
- Runtime imports resolved from `/opt/ntv3-venv/lib/python3.12/site-packages`; compiled messages resolved to `/opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/execution/messages.cpython-312-x86_64-linux-gnu.so`. Tests executed from `/tmp` with importlib.

Phase 4 results: settings/release contract `125 passed`; reuse contract `1 passed`; Task 4.4P migration/grant/concurrency `138 passed`; SDK `168 passed`; Strategies shared/fill/risk/six-path `578 passed`; Task 8 identity `228 passed`; installed-wheel core `486 passed, 1 skipped`.

The release image was built exactly once from the final product/test head and was not rebuilt after success.

## Canonical Phase 3 reuse and remaining boundaries

- Canonical Phase 3 reused `nt-v3-accounting-task44:8c07a124c6c0` with digest `sha256:f141d04939103934bc2198c91a11d51a562cde95416b0a59da6541788963005d`, exact revision/source/mode/tree/materials/wheel labels, and no wheel or image build. It passed settings/reuse `21`, schema `63`, SDK `176`, attribution `39`, wallet `134`, reset `49`, UI contract `55` with `1 skipped`, Playwright `17`, reused-image core `453`, and Strategies `187`. Successful evidence: `docs/sys_docs/_forensics/accounting/phase3/2026-11-18T09-00-01Z-8c07a124c6c0.md`.
- At the final source/test head, the canonical Task 4.4 selected accounting filter passed `335` with `633 deselected` and one known deprecation warning.
- Full accounting at the final source/test head passed `968` with one known deprecation warning.
- Standalone Task 8 identity passed `228`; settings/release-manifest/default-off passed `125`.
- Phase 4 planned checkpoint passed with the required Strategies repository. A prior metadata-only invocation omitted `STRATEGIES_REPO` and exited `3` before collection; it performed no build or state change.
- Phase 4 list output: 144 lines, SHA-256 `815b7715d02cd0327658e101f62542d8740faa8e5c2bc6a414f7184cd13be548`. Phase 3 list output: 60 lines, SHA-256 `6fe1e00769aadcdd2ccb2e0545cc2391d8183d8420c51bc142e0ceaef8245a54`.
- The reviewed scoped Ruff command passed: `python3 -m ruff check alembic/versions/016_fixed_capital_reservations.py nui/sdk/client.py tests/accounting`. Scoped cross-repository `py_compile`, worktree/index/range `git diff --check`, manifest/default-off, and immutable-file checks passed.
- A supplemental broad historical-range Ruff audit found pre-existing `I001` import ordering in `nautilus_core/tests/integration_tests/adapters/binance/test_execution_spot.py`, introduced at `42e892a` and outside the reviewed Task 4.4 Ruff scope. It is recorded as non-blocking debt and was not edited.

## UI and cleanup proof

- The DB-backed unknown-PnL flow preserves separate account truth: Portfolio unknown values remain em dashes, then Account reports its independent stale signed-account authority and unknown wallet balance rather than zero or an unscoped core snapshot.
- The corrected critical chain contains `001_after_visit_root.png` through `011_after_click_account.png` under `tmp/screenshots/AccountingStrategyWallets/incomplete_shared_core_pnl_fails_closed/`: Portfolio before/after at 005/006, settled capital summary at 007, Logs & Reports before/after at 008/009, and Account before/after at 010/011.
- Protocol-qualified frame `006_after_click_link_portfolio.png` was captured only after the route-interception promise proved the response was actively held and the hook asserted em dashes for all six dependent cards with no false `$0`; its post-canonical-Phase-3 SHA-256 is `7a93b28a053bf90fe10e2ed16f35d6c4c78aba135d387ecc5f68f2360ce8921f`.
- The synchronized focused flow passed `1/1` in 10.9 seconds; the prebuild full UI spec passed `17/17` in 34.3 seconds, and canonical Phase 3 passed the same `17/17` lane in 29.6 seconds. Complete known-zero and settled HTTP 503 fallback remain in the passing full lane. Current UI inventory is 100 PNG files and zero error frames.
- The Task 4.4 source-manifest checkpoint passed `2/2` after the manifest was advanced to `nt_data.js` SHA-256 `90835fdf6479a99511647deea20dd9f102463ffcd83ad516c822041ee3727ab1`, frontend contract SHA-256 `df58ee9c348847d09b74ed39211d9d4fb43e2494fd6f80fd45333e2c4a67e93f`, and UI spec SHA-256 `3c5ce80defaff7c634736d2bf377e8a9ba423d1f1c7c026fc957580cdfa0f932`.
- The exact private `@playwright/test@1.65.0` bootstrap and its four-link root shim were validated, used for canonical Phase 3, then removed. The pre-existing frontend `node_modules` remains intact.
- No disposable test container remains, and no container references the final image. Protected generated evidence, screenshots, and test results are preserved and will not be staged.
- After all builds and tests, `docker builder prune -af` cleared `12.14GB` of reclaimable builder cache and left builder cache at `0B`; dangling-image pruning reclaimed `0B`. The tagged final image retained its exact ID, digest, and labels after cleanup.

## Handoff status

Task 4.4E is review-ready at NT-V3 product/test head `8c07a124c6c05d79308b55753fb74df0ec81ece4` and Strategies head `ce0fbe1493e8d48c902c8fb8a63047376f696900`, with the final evidence refresh committed separately from product/test provenance. Sequential specification review and then quality/security review remain required. Nothing in this proof authorizes deployment or any live accounting/trading action.
