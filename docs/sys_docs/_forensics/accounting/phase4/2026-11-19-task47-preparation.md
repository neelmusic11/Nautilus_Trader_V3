# Task 4.7 Binance demo-reset preparation

## Authorization and hard stop

- Offline preparation is authorized at NT-V3 `13bc70981a3c213c590fbed4f9ae8df10f02b9a1` and Strategies `ce0fbe1493e8d48c902c8fb8a63047376f696900`.
- Current Binance state is a disposable demo account. It does not block development, but no account action is part of this preparation.
- The operator will perform the external Binance demo reset after preparation and will explicitly confirm completion.
- No signed read, order/position action, exchange reset, PostgreSQL reset/migration, operational overlay change, container recreation, image retag, mode transition or canary is authorized before that confirmation.

## Operator capital contract

| Strategy | Canonical ID | Venue path | Fixed capital | Leverage ceiling | Gross/inventory ceiling |
|---|---|---|---:|---:|---:|
| S3 | `s3_machete_v8b_binance_nt` | Futures | `400 USDT` | `3x` | `1200 USDT` |
| S4 | `s4_ralli_v1_binance_nt` | Futures | `400 USDT` | `3x` | `1200 USDT` |
| S5 | `s5_elliotv5ho_30m_binance_nt` | Futures | `400 USDT` | `3x` | `1200 USDT` |
| S6 | `at_v11_ho_binance_nt` | Futures | `400 USDT` | `3x` | `1200 USDT` |
| S8 | `s8_elliotv5ho_5m_binance_nt` | Futures | `400 USDT` | `3x` | `1200 USDT` |
| S11 | `ns4dca_ctl_binance_nt` | Spot | `400 USDT` | none | `400 USDT` |

Total fixed opening capital is `2400 USDT`; signed residual is HOUSE. Existing regime logic may select leverage below the ceiling.

## Read-only startup audit

- Live PostgreSQL migration head: `014_extend_strategy_accounting`.
- Futures pool: `STALE`, reason `income observation unavailable`.
- Epoch: `RECONSTRUCTING`; baseline and allocation hash absent.
- Active fixed allocations: `0`.
- Income watermark last successful fetch: `2026-10-29 02:57:08.717+00`.
- Accounting coordinator: exited, exit `137`; its last log repeats conflicting income-identity evidence.
- Runtime modes: `STRATEGY_ACCOUNTING_MODE=off`; no running service has an explicit reservation mode.
- Five Futures containers are running but unhealthy; S11 is running/healthy but its recent log contains a Binance client error.
- Runtime source worktree is older and contains protected tracked/untracked changes; it will not be reset or used as release build input.
- Final Task 4.6 artifacts remain isolated and unused by operational containers: runner `b02b9b6c...`, manager `e87562cf...`, relay `2fa05521...`.
- Task 4.6 omitted the accounting coordinator; an exact-head isolated coordinator artifact is required before deployment.

## Identity evidence

- `docs/NT_V3_CANONICAL_DEVELOPMENT_PLAN_2026_06_11.md` identifies `S6 AT-V11` and slot `s6-at-v11-ho`.
- `strategies/CANONICAL_CONFIG_SUPERSET.yaml` maps `at_v11_ho_binance_nt` to S6.
- Strategies source path is `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance`.
- Runtime overlay `at-v11-ho.yml` publishes `NAUTILUS_UI_STRATEGY_ID=at_v11_ho_binance_nt`.

## Next action

The Task 4.7 coordinator release contract is committed at `c2482f9` and has not yet been executed. It creates only `nt-v3-accounting-task47-coordinator:<12sha>` and explicitly forbids changing `nt-v3-accounting-coordinator:latest`.

The reset packet under `task47-demo-reset/` now retains:

- all six canonical strategy IDs and Strategies-source paths;
- the five ignored runtime overlay hashes, ownership, service/container identities, and unchanged post-preparation hashes;
- a reviewable but unapplied patch adding fail-closed reservation-mode wiring;
- ten successful in-memory Compose renders (`off` and `observe` for each ignored overlay);
- the exact six-entry `400 USDT` target vector, five `1200 USDT` Futures gross ceilings, S11's `400 USDT` unleveraged Spot ceiling, and residual HOUSE rule;
- explicit post-reset stop conditions. No withdrawal or probe order is permitted.

The older reviewed `${CAPITAL_RESERVATION_MODE-off}` form is intentional: unset defaults to `off`, while an explicitly empty value reaches immutable Settings validation and fails closed. Preparation therefore corrected the draft `${...:-off}` wording instead of weakening that boundary.

## Final offline preparation result

- Clean release head: NT `3dd581e77744ffc8981763faecd5946f269d3d1a`; Strategies `ce0fbe1493e8d48c902c8fb8a63047376f696900`.
- Release-contract tests: `100 passed`.
- Full accounting: `1008 passed`, one known `datetime.utcnow()` deprecation warning, `784.65s`.
- Strategies capital, entry, risk, and regime checks: `363 passed`.
- Base/S11/template Compose renders and all ten proposed ignored-overlay renders passed.
- Immutable revision 014 and init 55 hashes remain `17ff8bd3...79312` and `3bbed4b4...79e2`.
- Exactly one isolated coordinator was built: `nt-v3-accounting-task47-coordinator:3dd581e77744`, image ID `sha256:f9284dff4f1af07571d5a71b22e14b480927bfaddb31092de175b286e6accfa7`.
- Labels bind source `accounting-phase4-task47`, revision `3dd581e...`, input tree `b9b67025...`, and component `accounting-coordinator`.
- Every embedded coordinator/SDK hash matched. Offline default-off construction passed under `--pull=never --network none --read-only --rm`.
- Dependency closure hashes are pip `6a7cd9eb...35984` and dpkg `8ec1ed15...6198`; coordinator container references are `0`.
- Operational coordinator `latest` remains `sha256:06f0bf8f...298f`; Task 4.6 runner/manager/relay and Task 4.4 runner IDs are unchanged.
- Runtime overlays retain their original hashes. No reset, signed exchange/database read, backup, migration, overlay write, retag, container recreation, mode transition, canary, or deployment occurred.

Generated release evidence is `2026-11-19T05-04-46Z-3dd581e77744.md`, SHA-256 `bde9aa28...5744`. Its scope clarification distinguishes the coordinator-only invocation from inherited generic Phase 4 header context without altering the captured raw output. The structured result is `task47-demo-reset/preparation-results.json`.

Sequential specification and quality/security reviews are clean. Specification independently rechecked the six identities, exact Decimal target vector, unapplied patch, immutable migrations, one-build provenance, content hashes, operational tag preservation, and zero references. Quality/security rechecked explicit-empty fail-closed behavior, exact direct dependency pins and captured closures, the offline/read-only smoke boundary, absence of secret-shaped values, unchanged Task 4.6 artifacts, and byte-identical runtime overlays.

The preparation gate is complete. Stop and wait for the operator to confirm the Binance demo reset is complete.
