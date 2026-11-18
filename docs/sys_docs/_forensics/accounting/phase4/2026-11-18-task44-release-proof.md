# Task 4.4 release proof — review-ready, not deployed

## Classification and boundaries

- Final evidence assembled at `2026-11-18T06:33:11Z` from the isolated NT-V3 worktree on `codex/binance-accounting-phase4-integration` and the isolated Strategies worktree at `ce0fbe1493e8d48c902c8fb8a63047376f696900`.
- The first canonical Phase 4 attempt at `cc90827cb4100f36af17d084ec5232858a1db6b4` ended normally through the release lane's failure trap with `FAIL (exit 1)` during wheel export because the destination reported `no space left on device`; it was invalidated and is not counted.
- The host reboot occurred independently more than an hour later and was adopted as external runtime drift. No runtime restart was initiated by this task, and no live container was restarted, replaced, or altered by it.
- Runtime remained outside the release lane: deployed database revision 014, accounting modes off, and no deployment, migration, signed Binance read, accounting reset, allocation/baseline change, order action, position action, or display-mode enablement occurred.
- Deployed revision 014 and frozen init migration 55 were not modified. Their Git object hashes are `b0435d02eaaa342c4d9f142be551a86600712fab` and `6189002137c9a714b94a6194fdb2e3f0919f03b3`; SHA-256 values are `17ff8bd3145c6ac1465c5c02d72ad18d2f5b3e9f25c2ca74aaffc701a1c79312` and `3bbed4b45e9c41bf0b77653a2303194fcfeca49001a3cfe620f0a3c648fa79e2`.

## RED/GREEN chronology

1. `bae8d6b20163097543051f7eb1ec73d01258a7e2` added exact Phase 3 reuse of a validated Task 4.4 image. The first candidate then failed because installed-wheel core tests could not import the repository-only `nui` package. Candidate `sha256:ffa90b3cb769c05247046a0ef1f5648f1b18fb0d5c3872898d585902af3f991b` was recorded, confirmed unused by containers, removed, and its builder cache pruned.
2. `b34f950b3cef817e40d220149b046b95767d1571` added the narrow read-only `/release-test-deps/nui` mount and `PYTHONPATH`, while retaining `/tmp` execution and site-packages origin checks. The second candidate then exposed a future-time fixture evaluated during module collection. Candidate `sha256:dba6eb8152690150f61c1b3fe1feb868fca2351648cc96a7243d01f47c4702d4` was recorded, confirmed unused, removed, and its builder cache pruned.
3. `3d0667af9708cd81aea71e4111bde6411c609943` constructs the future timestamp at test execution. Repeated focused diagnostics and the mounted installed-wheel selection passed, followed by the one final successful Phase 4 wheel/image build.
4. `b1d051609241d71369820945a0a7071418d22785` is a post-build test-only alignment of the risk-calendar reset reason and current `activate_fixed_reset` fixture contract. The exact full accounting suite then passed; the release image was not rebuilt or retagged.
5. `ea594dc56e06de4e083dafc315656ba36e87e345` is a post-build test-only completion of the mandatory Account screenshot chain. Targeted Playwright passed `1/1`; the full UI spec passed `16/16`. The release image was not rebuilt or retagged.

The invalidated runs remain preserved as forensic evidence in:

- `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T04-38-09Z-bae8d6b20163.md`
- `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T05-02-15Z-b34f950b3cef.md`

## P1 quality-review correction

- Post-release visual review of frame 006 found that the first Portfolio paint rendered clean store defaults as `$0`/`+$0` while the DB-backed capital summary was still pending. The `3d0667a` artifact is therefore disqualified from final release qualification and must be replaced; its earlier PASS does not override this UI defect.
- RED held the real capital-summary response and failed synchronously on `Allocated equity first post-click paint`, received `$0`. GREEN uses endpoint-specific `capitalSummaryLoading` state so legacy fallback is permitted only after the capital-summary request settles.
- The focused unknown-PnL flow passed `1/1` in 9.6 seconds. Frame `006_after_click_link_portfolio.png` now shows em dashes for all six dependent cards and has SHA-256 `cb4cec37fcd7c9ff2b1c0f946b871ddb5bfe786aa326504edaddfc32f134b1cf`.
- A complete-response contract preserves genuine zero values, and the explicit HTTP 503 contract preserves intentional legacy fallback. The full corrected UI spec passed `17/17` in 29.6 seconds; the UI contract lane passed `55 passed, 1 skipped`.
- No replacement wheel or image may be built until this source, deterministic dist, tests, manifest, and evidence wording share one clean committed head.

## Prior release artifact — disqualified pending replacement

- Canonical Phase 4 command: `STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration bash scripts/test-accounting-release.sh phase4`
- Successful generated evidence: `docs/sys_docs/_forensics/accounting/phase4/2026-11-18T05-25-41Z-3d0667af9708.md`
- Image: `nt-v3-accounting-task44:3d0667af9708`
- Image ID and repo digest: `sha256:6cc0eaafa0f7a9652fbca03179f7b3e08b9739174e14600d069d2a6557bedc3e`
- Image size: `1370376521` bytes
- OCI revision/source/mode: `3d0667af9708cd81aea71e4111bde6411c609943`; `accounting-phase4-task44`; `release-wheel`
- Build input tree SHA-256: `420b8182218c1869ee97ce98d55cbef9e5242015b3232bab378c6084a052b8fe`
- Materials SHA-256: `1a4773e4c3780274888ef1fec64d785ef11f9057271769b1332470923352c4b8`
- Wheel SHA-256: `c123c853b7a8500478b37b982d6e08dd53a81424a1d73be472563dd0f2cc8bf9`
- Runtime imports resolved from `/opt/ntv3-venv/lib/python3.12/site-packages`; compiled messages resolved to the installed `.so`, with tests executed from `/tmp`.
- This prior artifact is tied to commit `3d0667a`. It was not rebuilt for later test-only corrections, and the P1 finding above now requires its invalidation and replacement from the corrected clean head.

Phase 4 results: settings/release contract `125 passed`; reuse contract `1 passed`; Task 4.4P migration/grant/concurrency lane `138 passed`; SDK `168 passed`; Strategies shared/fill/risk/six-path lane `578 passed`; Task 8 identity `228 passed`; installed-wheel core `486 passed, 1 skipped`.

## Canonical Phase 3 reuse and remaining boundaries

- Canonical Phase 3 reused the exact image above and did not build another wheel or image. Successful evidence: `docs/sys_docs/_forensics/accounting/phase3/2026-11-18T05-49-45Z-3d0667af9708.md`.
- Phase 3 results: settings/reuse `21 passed`; schema `63 passed`; SDK `176 passed`; attribution `39 passed`; wallet `134 passed`; reset `49 passed`; UI contract `55 passed, 1 skipped`; Playwright `16 passed`; reused-image core `453 passed`; Strategies `187 passed`.
- Selected accounting: `335 passed, 633 deselected` with one known deprecation warning.
- Full accounting at the final test head: `968 passed` with one known deprecation warning.
- Standalone Task 8 identity: `228 passed`. Current-head settings/manifest/default-off: `125 passed`.
- Phase 4 list output: 143 lines, SHA-256 `a983c0a3df9e336b3a78d69454eb53e04994aff0a332bc0ed06b48118b3df047`. Phase 3 list output: 60 lines, SHA-256 `6fe1e00769aadcdd2ccb2e0545cc2391d8183d8420c51bc142e0ceaef8245a54`.
- Ruff, `py_compile`, `git diff --check`, source-manifest/default-off checks, and immutable-file checks passed. The diff from release commit `3d0667a` through the pre-evidence head contains only the two post-build test files.

## UI and cleanup proof

- The corrected DB-backed unknown-PnL flow preserves separate account truth: Portfolio unknown values remain em dashes, then Account reports its independent stale signed-account authority and an unknown wallet balance rather than zero or an unscoped core snapshot.
- Corrected screenshots: `tmp/screenshots/AccountingStrategyWallets/incomplete_shared_core_pnl_fails_closed/001_after_visit_root.png` through `011_after_click_account.png`. Portfolio is captured before/after at 005/006; the settled DB state at 007; Logs & Reports at 008/009; Account at 010/011.
- Full corrected UI inventory: 100 PNG files and zero `_error_` frames. The targeted critical flow passed `1/1` in 9.6 seconds; the complete spec passed `17/17` in 29.6 seconds.
- The exact private `@playwright/test@1.65.0` bootstrap and its four-link root shim were validated, used only for the UI rerun, then removed. The pre-existing frontend `node_modules` remains intact.
- No disposable test container remained. Protected generated evidence, screenshots, and test results were preserved and not staged.
- Failed-candidate builder cache was pruned to zero before the final build. After all release and UI verification completed, the remaining unused builder cache was pruned from 12.14 GB to 0 B; dangling-image pruning reclaimed 0 B. The tagged final release image and every operational image retained the same IDs, and no old candidate tag remains.

## Handoff status

The corrected source/test/dist/manifest/evidence head is a pre-build candidate only. The disqualified `3d0667a` image must be invalidated before one fresh canonical Phase 4 build and exact Phase 3 reuse run. Nothing in this proof authorizes deployment or any live accounting/trading action.
