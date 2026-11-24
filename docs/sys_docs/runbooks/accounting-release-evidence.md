# Accounting Release Evidence

The accounting release lane is a focused contract gate. It deliberately avoids broad repository collection, signed Binance reads, deployment, container restarts, database migration, and runtime mode changes.

## Commands

From the NT-V3 repository root:

```bash
./scripts/test-accounting-release.sh --list phase1
./scripts/test-accounting-release.sh phase1
./scripts/test-accounting-release.sh --list phase2
./scripts/test-accounting-release.sh phase2
```

Set `STRATEGIES_REPO` to a reviewed Nautilus_Strategies checkout when the cross-repository safety section is required. The lane records an initial checkout HEAD as reference only, then immediately before the strategy tests requires a clean checkout, re-resolves HEAD, and compares `STRATEGIES_COMMIT` exactly when supplied. Immediately after the tests—even when they fail—it requires the same HEAD and a clean status. Only that final proof is recorded as the actual tested SHA, alongside a `PASSED` or `FAILED` section result. Status-command failures are `UNVERIFIED`, dirty checkouts are `DIRTY`, and HEAD changes are `UNSTABLE`; each state fails the lane and is recorded even when detected before tests. When only `STRATEGIES_COMMIT` is supplied, it is labelled reference-only and not exercised, and the strategy section is explicitly recorded as skipped. Manager/SDK/schema, source/schema reuse, existing NT-V3 safety regressions, vendored core, and selected UI sections remain mandatory.

The vendored-core section builds `runner/Dockerfile` with `NT_CORE_BUILD_MODE=local`, the same default build mode used by demo runners. The selected UI section builds the disposable PostgreSQL fixture image from `postgres/Dockerfile`. The artifact records both resulting image revisions. The lane runs explicit accounting/core test paths and never performs broad collection of `tests/migration`, the complete vendored tree, or runtime-data directories.

The Phase 2 lane is an explicit extension, not broad collection. It runs journal schema; Futures/Spot ledger and cashflow; reset/restart; calendar; coordinator rebuild/reconciliation; reuse/do-not-create; and selected accounting plus identity-repair UI sections. The UI tests implement the mandatory numbered screenshot chain, including before/after frames for clicks and an error frame on failure, under `tmp/screenshots/`. Phase 2 does not run or modify the Strategies repository; a supplied Strategies SHA remains reference-only and not exercised.

## Evidence format

Each real run writes one revision-labelled Markdown artifact under:

```text
docs/sys_docs/_forensics/accounting/<phase>/<UTC-time>-<NT-V3-short-commit>.md
```

Every artifact contains:

- NT-V3 commit;
- Strategies checkout HEAD and actual tested SHA, or an optional Strategies reference commit labelled reference-only and not exercised;
- UTC run time;
- exact command;
- result and propagated exit code; and
- image revision when a container participates.

Phase 2 artifacts also state that demo accounting reset and operator canary are `NOT EXERCISED (authorization-gated)` and soak is `NOT EXERCISED (out of scope)`. These labels must not be upgraded from automated fixture results.

On Linux, the exact command is the shell-quoted current process argument vector from `/proc`; this preserves an explicit interpreter such as `bash scripts/test-accounting-release.sh phase1`. On platforms without procfs, the lane falls back to shell-quoting `$0` and the original, pre-option-processing arguments.

`ACCOUNTING_EVIDENCE_ROOT` may redirect evidence to a disposable directory for contract tests. `ACCOUNTING_RELEASE_INJECT_FAIL_SECTION` is test-only and deliberately fails the named child section with exit 97 so failure propagation can be proven without a signed read or runtime mutation.

## Baseline debt separation

The audited clean-base safety run is 309 passed with one pre-existing static failure: `tests/test_terminal_kill_latch_schema.py::test_init_count_is_updated_for_the_new_latched_schema_file` still expects literal `EXPECTED_COUNT = 56`, while the canonical count is 57 after migration 58. The focused lane deselects only that exact assertion and names it in every artifact. It does not fix, hide, or reinterpret the debt, and no new failure may be added to the exclusion.

Historical full-suite collection also has unrelated migration, vendor, compiled-core, and package-name defects. Those remain separately tracked baseline debt; the accounting lane selects its owned contracts explicitly.

## Authority boundary

This lane has no deployment authority. It must not start or restart the application stack, apply schema changes, reset accounting state, alter allocations, or change `ACCOUNTING_MODE`. Its SDK tests use mocked transport and perform no signed Binance reads. A successful artifact is test evidence only; it does not authorize a live canary, mode transition, container rollout, or production accounting change.
