# Risk Snapshot

## Risk Classification

- Level: critical
- Reason: the target controls live leveraged trading, money authority, account identity, database migrations, emergency exits, and lifecycle reactivation.

## Primary Risk Areas

- Production impact: premature RUNNING or failed emergency reduction can increase or strand live exposure.
- Data or schema risk: weak binding/evidence constraints can authorize the wrong account or reuse stale/contradictory evidence.
- Deployment/runtime risk: NautilusTrader defaults/reset behavior can expose ACTIVE before the desired state is restored.
- Security or secrets risk: credential rotation or permission drift can bind the correct account to an unsafe key.
- User-facing regression risk: strategy signal/sizing, S11 Spot behavior, intent semantics, and historical reports must remain unchanged.

## Required Controls

- Planning required: authoritative reviewed spec and master plan with exact task dependencies and stop conditions.
- Tests required: unit, migration, concurrency, restart/fault-injection, Hedge-leg, reconciliation-coverage, correction-lineage, rate-budget, and release-lane tests.
- Runtime verification required: pre-callback REDUCING sentinel, exact signed identity/mode checks, complete typed reconciliation, and structured quiescence attestation.
- Deployment verification required: immutable digests, credential permission evidence, one ACTIVE observer, rate budget, flat/orderless proof, and explicit activation CAS.
- Independent review required: corrected specification, each plan chunk, temporary core patch, offline release evidence, canary evidence, finality-horizon selection, cutover, and core-upgrade patch removal.

## Known Unknowns

- Binance income publication has no authoritative completeness watermark; the operational horizon must be measured during the canary and separately approved.
- Sub-account/demo entitlement, stable signed account identifier, read-only key limits, and permission-observation behavior require documentary and canary confirmation.
- Worst-case request-weight scope across account keys, UID and IP requires measurement for the actual account tier.
- S11 Spot inventory/cost-basis authority remains unavailable until separately proven complete.

## Stop Conditions

- Exact physical-account exclusivity, signed identity, position mode, per-symbol leverage/margin mode, or credential permissions cannot be proven.
- The v1.224 exact-leg REDUCING backport cannot prove no-cross/no-flip behavior for both Hedge legs.
- Execution reconciliation cannot prove complete coverage of every local and venue work domain.
- Model-v2 can write legacy virtual-owner state or activate before dispatch retirement.
- Capital correction, withdrawal, collateral ceiling, or pending-exposure invariants fail.
- Observer fleet request weight cannot be kept within measured venue limits with restart headroom.
- Any external/live action lacks fresh explicit user authorization.

## Architecture-Authority Reconciliation — 2026-11-25

- Canonical deployed base:
  `3af26a9536547dbe7df61ae0c9224a2eb4007546`.
- Restored reviewed authority source:
  `964fa955bed25995c0f820ac4dfae73fdf0ad632`.
- Canonical migration head: 018.
- Historical unmerged migration 019: reserved forensic identity only; importing,
  executing, or reusing it is a stop condition.
- Authority-PR merge does not authorize PLAN-T00. A fresh exact-main validation and
  separate explicit authorization remain mandatory.
