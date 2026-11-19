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

Next, run the complete non-build offline gate. Only after it passes may the isolated coordinator be built exactly once. Stop again after clean reviews and the isolated coordinator artifact; wait for operator reset confirmation.
